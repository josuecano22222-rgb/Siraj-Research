# SIRAJ guided onboarding — tutorial index

Ten steps in dependency order take you from an empty site to a searched,
mapped, sourced registry. Every step gives you a goal, the prerequisites,
a field-by-field explanation (meaning, required/optional, formats, common
mistakes), a worked example, and a validation checkpoint (“you should now
see…”) before linking to the next step.

Each file is **bilingual**: the English guide first, then the same guide
in العربية. The in-app *Getting started* card (workspace → bottom-right,
backed by the *SIRAJ Research Setup* Module Onboarding record) is deliberately
shorter than this reference:
**seven records**. Its five required steps are the first real
records — Source, Place, Person, organization and event — and each of those
five forms carries a guided Form Tour. The ten tutorials below remain the
full field-level reference, including the specialist workflows that are not
checklist gates.

## Before you begin

Open the **SIRAJ Research workspace** (`/desk/siraj-research`; `/app/...`
redirects there in v16). The workspace groups every DocType into sections
with live counts, and the floating *Getting started* card sits bottom-right.
Everything below is driven from here; the card can be collapsed, hidden for a
day, or skipped, and **Start Step** opens the record and its field guide.

The checklist holds **seven records**: five required data-entry steps, an
optional geography-and-settings step for administrators (it validates the
active boundary dataset in Geo Settings), and an optional closing quality
review. Advanced capabilities — military units, relationships, supporting
data, search — stay in the Dock Sidebar and in these tutorials; they are not
setup gates. The read-only **SIRAJ Viewer** role is not shown the checklist
(it could never finish the required steps), but every role can replay a form
tour from **Menu → Take a guided tour**.

**Coverage (v2.0.0).** The shipped hierarchy, boundary and gazetteer data
covers **Israel and Palestine (IL/PS) only**. Coordinates anywhere on Earth
are stored and displayed exactly as entered (never rounded), but
place/boundary matches outside IL/PS return nothing until you import data
for your region — see [map-search.md](../map-search.md).

## The ten steps

| # | Step | In-app record(s) | File |
|---|---|---|---|
| 1 | Settings — language, defaults, offline data, map data, roles | *Set up your geography and settings* (optional; SIRAJ Settings is linked from it) | [01-settings.md](01-settings.md) |
| 2 | Locations — hierarchy and coordinate auto-fill | *Set up your geography and settings* (optional) · **Add a Place** (required, with tour) | [02-locations.md](02-locations.md) |
| 3 | Sources — reliability rating | **Create your first Source** (required, with tour) | [03-sources.md](03-sources.md) |
| 4 | Individuals — family links | **Register a Person** (required, with tour) | [04-individuals.md](04-individuals.md) |
| 5 | Organizations | **Add an organization** (required, with tour) | [05-organizations.md](05-organizations.md) |
| 6 | Military units — unit → parent, affiliation, location, commander | *No checklist record; Dock Sidebar + this tutorial* | [06-military-units.md](06-military-units.md) |
| 7 | Events — date precision, location, participants, sources | **Add an event** (required, with tour) | [07-events.md](07-events.md) |
| 8 | Relationships — types, direction, date range, confidence, source | *No checklist record; Dock Sidebar + this tutorial* | [08-relationships.md](08-relationships.md) |
| 9 | Other essential data — tags, documents, attachments, import/export | *No checklist record; this tutorial* | [09-supporting-data.md](09-supporting-data.md) |
| 10 | Searching everything, including the map | *No checklist record; workspace shortcuts + this tutorial* | [10-searching.md](10-searching.md) |

After the ten steps: [common-errors.md](common-errors.md) (what usually
goes wrong and how to fix it) and [quick-reference.md](quick-reference.md)
(the one-page card). The checklist closes with the optional *Review data
quality* report; the tutorial’s quality loop is section “Keep the data
clean” in step 9. Form tours are on demand: **Menu → Take a guided tour**
starts one at any time, whatever the site-wide checklist says. They keep no
per-user completion record, so every run begins at the first step.

## Fresh vs upgraded sites

The `Onboarding Step`, `Module Onboarding` and `Form Tour` records ship as
app JSON and are upserted by `bench migrate` on every install and upgrade,
so the checklist and its tours match this configuration on both. If your
site predates V2.0.0, run `bench migrate` once after pulling the update.

---

# دليل التهيئة الموجَّه — فهرس الخطوات

خذك خطوة بخطوة من موقع فارغ إلى سجلّ مُبحث ومُرسَّ ومُسنَد: عشر خطوات
بترتيب التبعية. كل خطوة تمنحك هدفًا، والمقدّمات، وشرحًا حقلًا بحقل
(المعنى، إلزامي/اختياري، الصيغ، الأخطاء الشائعة)، ومثالًا عمليًا،
ونقطة تحقق («يجب أن ترى الآن…») مع رابط إلى الخطوة التالية.

كل ملف **ثنائي اللغة**: الدليل بالإنجليزية أولًا، ثم نفسه بالعربية.
قائمة المهام داخل التطبيق (مساحة العمل → *تهيئة سراج للبحوث*، كتلة
تهيئة الوحدة) أقصر من هذا الدليل عمدًا: **سبعة سجلات**. خطواتها
الإلزامية الخمس هي أول السجلات الحقيقية — المصدر والمكان والشخص والمؤسسة
والحدث — ولكل من هذه النماذج الخمسة جولة موجَّهة. تبقى الدروس العشرة
المرجع الكامل حقلًا بحقل، بما فيها المسارات التخصصية غير المشروطة في
القائمة.

## قبل أن تبدأ

افتح **مساحة عمل أبحاث السراج** (`/desk/siraj-research`؛ ويُعاد توجيه
`/app/...` إليها في v16). تجمع المساحة كل أنواع المستندات في أقسام
بعدّادات حيّة، وكتلة التهيئة في الأعلى.

تحتوي القائمة **سبعة سجلات**: خمس خطوات إلزامية لإدخال البيانات، وخطوة
اختيارية للجغرافيا والإعدادات للمسؤولين (تتحقق من مجموعة الحدود النشطة
في إعدادات الجغرافيا)، ومراجعة جودة اختيارية ختامية. تبقى القدرات
المتقدمة — الوحدات العسكرية والعلاقات والبيانات المساندة والبحث — في
الشريط الجانبي وفي هذه الدروس، وليست شروط إعداد. لا تُعرض القائمة لدور
**مشاهد سراج** للقراءة فقط (لأنه لن يستطيع إكمال الخطوات الإلزامية)، لكن
كل دور يستطيع إعادة تشغيل جولة النموذج من **القائمة ← ابدأ جولة موجَّهة**؛
ولا تُحفظ حالة إكمال لكل مستخدم، فتبدأ كل جولة من خطوتها الأولى.

**التغطية (الإصدار 2.0.0).** بيانات التسلسل الهرمي والحدود والدلائل
المُضمَّنة تغطي **إسرائيل وفلسطين (IL/PS) فقط**. تُخزَّن الإحداثيات في
أي مكان على الأرض كما أُدخلت تمامًا (دون تقريب)، لكن مطابقة المواقع
والحدود خارج IL/PS لن تُرجع شيئًا حتى تستورد بيانات منطقتك — انظر
[map-search.md](../map-search.md).

## الخطوات العشر

| # | الخطوة | السجل داخل التطبيق | الملف |
|---|---|---|---|
| 1 | الإعدادات — اللغة، الافتراضيات، البيانات دون اتصال، بيانات الخريطة، الأدوار | *جهّز الجغرافيا والإعدادات* (اختيارية؛ إعدادات سراج مرتبطة بها) | [01-settings.md](01-settings.md) |
| 2 | المواقع — التسلسل الهرمي والتعبئة التلقائية للإحداثيات | *جهّز الجغرافيا والإعدادات* (اختيارية) · **أضِف مكانًا** (إلزامية، مع جولة) | [02-locations.md](02-locations.md) |
| 3 | المصادر — تقييم الموثوقية | **أنشئ أول مصدر** (إلزامية، مع جولة) | [03-sources.md](03-sources.md) |
| 4 | الأفراد — روابط العائلة | **سجّل شخصًا** (إلزامية، مع جولة) | [04-individuals.md](04-individuals.md) |
| 5 | المؤسسات | **أضِف مؤسسة** (إلزامية، مع جولة) | [05-organizations.md](05-organizations.md) |
| 6 | الوحدات العسكرية — الوحدة→الأعلى، الانتماء، الموقع، القائد | *لا سجل في القائمة؛ الشريط الجانبي + هذا الدرس* | [06-military-units.md](06-military-units.md) |
| 7 | الأحداث — دقة التاريخ، الموقع، المشاركون، المصادر | **أضِف حدثًا** (إلزامية، مع جولة) | [07-events.md](07-events.md) |
| 8 | العلاقات — الأنواع، الاتجاه، نطاق التاريخ، الثقة، المصدر | *لا سجل في القائمة؛ الشريط الجانبي + هذا الدرس* | [08-relationships.md](08-relationships.md) |
| 9 | البيانات الأساسية الأخرى — الوسوم، المستندات، المرفقات، الاستيراد/التصدير | *لا سجل في القائمة؛ هذا الدرس* | [09-supporting-data.md](09-supporting-data.md) |
| 10 | البحث في كل شيء بما في ذلك الخريطة | *لا سجل في القائمة؛ اختصارات المساحة + هذا الدرس* | [10-searching.md](10-searching.md) |

بعد الخطوات العشر: [common-errors.md](common-errors.md) (ما يتعارض
عادةً وكيف تصلحه) و[quick-reference.md](quick-reference.md) (بطاقة
صفحة واحدة). تُغلق القائمة بتقرير «مراجعة جودة البيانات» الاختياري؛
وحلقة الجودة موضّحة في قسم «حافظ على نظافة البيانات» من الخطوة 9.
جولات النماذج عند الطلب: **القائمة ← ابدأ جولة موجَّهة** تبدأ أي جولة
في أي وقت، بصرف النظر عن القائمة الموقعية؛ ولا تُحفظ حالة إكمال، فتبدأ
كل جولة من خطوتها الأولى.

## المواقع الجديدة مقابل المُرقَّعة

سجلات *خطوة التهيئة* و*تهيئة الوحدة النمطية* و*جولة النموذج* تُشحن
كملفات JSON وتُحدَّث عبر `bench migrate` عند كل تثبيت وترقية، فتتطابق
القائمة وجولاتها مع هذا الإعداد في الحالتين. إن كان موقعك أقدم من
الإصدار 2.0.0، شغّل `bench migrate` مرة بعد السحب.
