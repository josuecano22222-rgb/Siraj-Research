// Start the Chromium that CHROME_PATH names, for the tests in this folder.
const puppeteer = require('puppeteer-core');

exports.launch = () => {
  if (!process.env.CHROME_PATH) throw new Error('Set CHROME_PATH to a Chromium or Chrome binary.');
  return puppeteer.launch({
    executablePath: process.env.CHROME_PATH,
    args: ['--no-sandbox', '--disable-setuid-sandbox', '--disable-dev-shm-usage'],
    headless: true,
  });
};
