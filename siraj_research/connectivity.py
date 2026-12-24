"""Contact with other servers: the one gate for every request that leaves the bench.

SIRAJ works from local data. A request to another server is an extra, so it may
never delay or break the work that asked for it:

* Nothing leaves the bench while *Geo Settings → Work offline* is on, or while
  ``siraj_work_offline`` is set in ``site_config.json``.
* A request ends within its time limit whatever the cause, including a name
  server that does not answer, for which HTTP libraries have no limit.
* A server that fails is left alone for a while. All workers share this through
  Redis, so an outage costs one wait instead of one wait per click.
* Every failure has a reason. "No internet connection" and "this service refuses
  the key" need different actions from an administrator.
"""

from __future__ import annotations

import errno
import json
import queue
import socket
import threading
import time
from collections.abc import Callable
from contextlib import suppress
from urllib.parse import urljoin, urlsplit

import frappe
import redis
import requests
from frappe import _

from siraj_research import __version__

#: How long a failing server is left alone, in seconds, after each failed round.
PAUSES = (15, 30, 60, 120, 300, 900)
_REFUSED_PAUSE = 300
_KEEP_STATE = 7 * 86400
#: Requests that run at the same time in one web worker. The others wait in their
#: own thread, never in the request of a user.
_PARALLEL = 6

_SESSION = requests.Session()
_SESSION.mount("https://", requests.adapters.HTTPAdapter(pool_connections=8, pool_maxsize=_PARALLEL))
_SLOTS = threading.BoundedSemaphore(_PARALLEL)
#: Start times of the running requests of this process, per host.
_RUNNING: dict[str, dict[int, float]] = {}
#: Addresses whose answers are on their way to ``fetch_and_keep``.
_COMING: set[str] = set()


class Unavailable(Exception):
	"""No usable answer. ``reason`` is one of the keys of ``reason_text``."""

	def __init__(self, host: str, reason: str, retry_at: float = 0.0):
		super().__init__(f"{host}: {reason}")
		self.host, self.reason, self.retry_at = host, reason, retry_at


class Pending(Exception):
	"""The answer is not here yet. It is stored as soon as it comes."""


def reason_text(reason: str) -> str:
	return {
		"disabled": _("This site works offline: it does not contact other servers."),
		"offline": _("There is no connection to the internet."),
		"timeout": _("The service does not answer."),
		"busy": _("The service is busy and asks to wait."),
		"refused": _("The service refuses the request. Check the key and the terms of use."),
		"error": _("The service reports an error."),
		"invalid": _("The answer is not usable. A login page or a filter in the network can cause this."),
	}.get(reason, "")


def enabled() -> bool:
	"""Whether this site may contact other servers at all."""
	if frappe.conf.get("siraj_work_offline"):
		return False
	return not frappe.get_cached_doc("Geo Settings").get("work_offline")


def user_agent() -> str:
	"""Who asks. Public services require a name and a way to reach the operator."""
	own = (frappe.get_cached_doc("Geo Settings").get("online_user_agent") or "").strip()
	return own or f"SIRAJ-Research/{__version__} (+https://github.com/josuecano22222-rgb/Siraj-Research)"


# ---------------------------------------------------------------------------
# What is known about a server
# ---------------------------------------------------------------------------
class _Server:
	"""The state of one server for this site. Usable in threads, which have no site."""

	def __init__(self, host: str):
		self.host = host
		self.key = frappe.cache.make_key(f"siraj_server:{host}")
		self.lock = frappe.cache.make_key(f"siraj_server_try:{host}")
		self.logger = frappe.logger("siraj_research")

	def load(self) -> dict:
		with suppress(redis.exceptions.ConnectionError):
			return json.loads(frappe.cache.get(self.key) or "{}")
		return {}

	def save(self, state: dict) -> None:
		with suppress(redis.exceptions.ConnectionError):
			frappe.cache.set(self.key, json.dumps(state), ex=_KEEP_STATE)

	def admit(self, limit: float) -> bool:
		"""Refuse at once while the server is paused; after that, let one request try.

		Returns whether this request is the one that tries.
		"""
		known = self.load()
		now = time.time()
		if not known.get("rounds"):
			if any(now - started > limit for started in list(_RUNNING.get(self.host, {}).values())):
				raise self.failed(now, "timeout")
			return False
		first = False
		if now >= known["retry_at"]:
			with suppress(redis.exceptions.ConnectionError):
				first = bool(frappe.cache.set(self.lock, 1, nx=True, ex=int(limit) + 1))
		if not first:
			raise Unavailable(self.host, known["reason"], known["retry_at"])
		return True

	def answered(self) -> None:
		known = self.load()
		if known.get("rounds") or time.time() - known.get("answered_at", 0) > 10:
			self.save({"answered_at": time.time()})

	def failed(self, started: float, reason: str, wait: float | None = None) -> Unavailable:
		known = self.load()
		if known.get("answered_at", 0) >= started:
			return Unavailable(self.host, reason)  # other requests succeed meanwhile: no outage
		rounds = known.get("rounds", 0)
		if known.get("failed_at", 0) < started:  # requests that fail side by side are one round
			rounds += 1
		pause = PAUSES[min(max(rounds, 1), len(PAUSES)) - 1]
		if reason == "refused":
			pause = max(pause, _REFUSED_PAUSE)
		now = time.time()
		retry_at = now + min(max(pause, wait or 0), 3600)
		self.save({"rounds": rounds, "reason": reason, "failed_at": now, "retry_at": retry_at,
		           "answered_at": known.get("answered_at", 0)})
		self.logger.warning("%s: %s, next try in %.0f s", self.host, reason, retry_at - now)
		return Unavailable(self.host, reason, retry_at)


def state(host: str) -> dict:
	"""``{"state": "ready" | "paused" | "unknown" | "disabled", …}`` without any request."""
	if not enabled():
		return {"state": "disabled", "reason": "disabled"}
	known = _Server(host).load()
	if known.get("rounds"):
		return {"state": "paused", "reason": known["reason"], "retry_at": known["retry_at"],
		        "answered_at": known.get("answered_at")}
	if known.get("answered_at"):
		return {"state": "ready", "answered_at": known["answered_at"]}
	return {"state": "unknown"}


def available(host: str) -> bool:
	"""False only while the server is known to fail, so that callers need not try."""
	known = state(host)
	return known["state"] in ("ready", "unknown") or (
		known["state"] == "paused" and time.time() >= known["retry_at"])


def forget(host: str) -> None:
	"""Try the server again at once: an administrator asked for it."""
	server = _Server(host)
	with suppress(redis.exceptions.ConnectionError):
		frappe.cache.delete(server.key, server.lock)


# ---------------------------------------------------------------------------
# Requests
# ---------------------------------------------------------------------------
class _Failure(Exception):
	def __init__(self, reason: str, wait: float | None = None):
		super().__init__(reason)
		self.reason, self.wait = reason, wait


def _seconds(value: str | None) -> float | None:
	return float(value) if (value or "").isdigit() else None


def _read(url: str, headers: dict, timeout: float, max_bytes: int) -> bytes | None:
	"""The body, or None if the server has no such document."""
	for _hop in range(3):
		with _SESSION.get(url, headers=headers, timeout=(min(timeout, 3.0), timeout), stream=True,
		                  allow_redirects=False) as response:
			status = response.status_code
			if response.is_redirect:
				target = urljoin(url, response.headers["Location"])
				if urlsplit(target).hostname != urlsplit(url).hostname or (
						url.startswith("https:") and not target.startswith("https:")):
					raise _Failure("invalid")  # the login page of a hotel network, for example
				url = target
				continue
			if status in (404, 410):
				return None
			if status == 429 or (status == 503 and response.headers.get("Retry-After")):
				raise _Failure("busy", _seconds(response.headers.get("Retry-After")))
			if status in (401, 402, 403, 407, 451):
				raise _Failure("refused")
			if status != 200:
				raise _Failure("error")
			body = bytearray()
			for chunk in response.iter_content(65536):
				body += chunk
				if len(body) > max_bytes:
					raise _Failure("invalid")
			return bytes(body)
	raise _Failure("invalid")


def _reason(exc: BaseException) -> str:
	if isinstance(exc, requests.exceptions.SSLError):
		return "invalid"
	cause: BaseException | None = exc
	while cause is not None:
		if isinstance(cause, socket.gaierror) or getattr(cause, "errno", None) in (
				errno.ENETUNREACH, errno.EHOSTUNREACH, errno.ENETDOWN):
			return "offline"
		inner = getattr(cause, "reason", None) or (cause.args[0] if cause.args else None)
		cause = cause.__cause__ or cause.__context__ or (inner if isinstance(inner, BaseException) else None)
	if isinstance(exc, requests.exceptions.RequestException | OSError):
		return "timeout"
	return "error"


def _start(url: str, headers: dict | None, timeout: float, max_bytes: int, usable, keep) -> tuple:
	"""Send the request in a thread. Returns the server, the start time and the answer to come.

	Looking up a name can take half a minute without a connection, and a server
	can send one byte at a time. Neither counts against the timeouts of an HTTP
	library, so the caller must be able to go on without the answer.
	"""
	server = _Server(urlsplit(url).hostname or "")
	if not enabled():
		raise Unavailable(server.host, "disabled")
	tries = server.admit(timeout + 1)
	headers = {"User-Agent": user_agent(), **(headers or {})}
	answer: queue.SimpleQueue = queue.SimpleQueue()
	running = _RUNNING.setdefault(server.host, {})
	began = time.time()

	def run():
		mark = threading.get_ident()
		try:
			with _SLOTS:
				known = server.load()
				if known.get("rounds") and not tries:  # the server failed while this request waited
					answer.put(Unavailable(server.host, known["reason"], known["retry_at"]))
					return
				running[mark] = started = time.time()
				try:
					body = _read(url, headers, timeout, max_bytes)
					if body is not None and usable and not usable(body):
						raise _Failure("invalid")
				except _Failure as failure:
					answer.put(server.failed(started, failure.reason, failure.wait))
					return
				except Exception as exc:  # the address can contain a key: never pass the text on
					answer.put(server.failed(started, _reason(exc)))
					return
				finally:
					running.pop(mark, None)
			server.answered()
			if keep:
				keep(body)
			answer.put(body)
		except Exception:
			server.logger.warning("%s: the answer could not be stored", server.host, exc_info=True)
			answer.put(Unavailable(server.host, "error"))
		finally:
			_COMING.discard(url)
			if tries:
				with suppress(redis.exceptions.ConnectionError):
					frappe.cache.delete(server.lock)

	if keep:
		_COMING.add(url)
	threading.Thread(target=run, daemon=True, name="siraj-request").start()
	return server, began, answer


def _result(answer: bytes | Unavailable | None) -> bytes | None:
	if isinstance(answer, Unavailable):
		raise answer
	return answer


def fetch(url: str, *, headers: dict | None = None, timeout: float = 4.0, max_bytes: int = 5 * 1024 * 1024,
          usable: Callable[[bytes], bool] | None = None) -> bytes | None:
	"""The document at ``url``; None if the server has none; ``Unavailable`` otherwise.

	``usable`` checks the content: a network with a login page answers every
	request with that page and with status 200.
	"""
	server, began, answer = _start(url, headers, timeout, max_bytes, usable, None)
	try:
		return _result(answer.get(timeout=timeout + 1))
	except queue.Empty:
		raise server.failed(began, "timeout") from None


def fetch_and_keep(url: str, keep: Callable[[bytes | None], None], *, patience: float,
                   headers: dict | None = None, timeout: float = 5.0, max_bytes: int = 5 * 1024 * 1024,
                   usable: Callable[[bytes], bool] | None = None) -> bytes | None:
	"""Like ``fetch``, but wait only ``patience`` seconds and raise ``Pending`` after that.

	The request goes on and ``keep`` stores its answer, for the next time that
	somebody asks. Until then the same document is not requested again. ``keep``
	runs in a thread without a site.
	"""
	if url in _COMING:
		_Server(urlsplit(url).hostname or "").admit(timeout + 1)  # notices a request that hangs
		raise Pending
	_server, _began, answer = _start(url, headers, timeout, max_bytes, usable, keep)
	try:
		return _result(answer.get(timeout=patience))
	except queue.Empty:
		raise Pending from None


def check(addresses: dict[str, dict], timeout: float = 4.0) -> None:
	"""Ask several servers side by side to learn their state, also those that are paused.

	``addresses`` holds the options of ``fetch`` for each address.
	"""
	asked = []
	for url, options in addresses.items():
		forget(urlsplit(url).hostname or "")
		with suppress(Unavailable):
			asked.append(_start(url, options.get("headers"), timeout, options.get("max_bytes", 5 * 1024 * 1024),
			                    options.get("usable"), None))
	deadline = time.time() + timeout + 1
	for server, began, answer in asked:
		try:
			answer.get(timeout=max(0.01, deadline - time.time()))
		except queue.Empty:
			server.failed(began, "timeout")
