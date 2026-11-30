# End-to-end check

Drives the real website in headless Chromium: register, error states, demo account, product page, estimate,
manual price, store (P&L, supply, forecast), settings. Requires the stack running with `DEMO_MODE=true`.

```bash
pip install playwright && playwright install chromium
BASE_URL=http://localhost:3000 SCREENSHOT_DIR=/tmp python e2e/run.py
```
