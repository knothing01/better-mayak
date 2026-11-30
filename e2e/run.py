"""End-to-end check of the website in headless Chrome against the local API (demo data)."""
import re, sys, time
from playwright.sync_api import sync_playwright, expect

import os
BASE = os.environ.get("BASE_URL", "http://localhost:3000")
OUT = os.environ.get("SCREENSHOT_DIR", "/tmp")
errors = []

with sync_playwright() as p:
    b = p.chromium.launch(args=["--no-sandbox"])
    page = b.new_page(viewport={"width": 1400, "height": 1000}, locale="ru-RU")
    page.on("console", lambda m: errors.append(f"console.{m.type}: {m.text}") if m.type == "error" else None)
    page.on("pageerror", lambda e: errors.append(f"pageerror: {e}"))

    # 1. Unauthenticated -> login page
    page.goto(BASE + "/products")
    page.wait_for_url("**/login", timeout=15000)
    print("redirected to login: ok")

    # 2. Register a fresh user, lookup fails gracefully (WB unreachable from this sandbox)
    page.goto(BASE + "/register")
    email = f"user{int(time.time())}@example.com"
    page.fill("input[type=email]", email)
    page.fill("input[type=password]", "password-123")
    page.click("button[type=submit]")
    page.wait_for_url("**/products", timeout=15000)
    expect(page.get_by_text("Пока нет отслеживаемых товаров")).to_be_visible(timeout=15000)
    page.fill("input[placeholder*='Артикул']", "не артикул")
    page.click("text=Анализировать")
    expect(page.get_by_text("Не похоже на артикул")).to_be_visible(timeout=15000)
    page.fill("input[placeholder*='Артикул']", "https://www.wildberries.ru/catalog/99999999/detail.aspx")
    page.click("text=Анализировать")
    # unknown article: "not found" when WB answers, "WB not responding" when WB is unreachable
    expect(page.get_by_text("Товар не найден на WB").or_(page.get_by_text("WB сейчас не отвечает"))).to_be_visible(timeout=60000)
    print("register + lookup error states: ok")
    page.goto(BASE + "/store")
    expect(page.get_by_text("Подключите API-токен WB")).to_be_visible(timeout=15000)
    page.click("text=Выйти")
    page.wait_for_url("**/login")

    # 3. Demo user: products -> detail -> estimate
    page.fill("input[type=email]", "demo@example.com")
    page.fill("input[type=password]", "demo-password")
    page.click("button[type=submit]")
    page.wait_for_url("**/products", timeout=15000)
    expect(page.get_by_text("Демо-данные")).to_be_visible(timeout=15000)
    expect(page.get_by_text("[ДЕМО] Платье трикотажное миди")).to_be_visible()
    page.screenshot(path=f"{OUT}/1_products.png", full_page=True)
    page.click("text=[ДЕМО] Платье трикотажное миди")
    page.wait_for_url(re.compile(r".*/products/\d+"))
    expect(page.get_by_text("Выкупов в день")).to_be_visible(timeout=15000)
    expect(page.get_by_text("Продажи за период")).to_be_visible(timeout=15000)
    # manual price entry goes into history
    page.fill("input[placeholder*='Цена на WB сейчас']", "2 199")
    page.click("button:has-text('Сохранить')")
    expect(page.get_by_text("введено вручную").first).to_be_visible(timeout=15000)
    page.fill("input[placeholder*='последняя известная']", "2290")
    page.click("text=Рассчитать")
    expect(page.get_by_text("Выкупы, шт.")).to_be_visible(timeout=15000)
    page.wait_for_timeout(800)
    page.screenshot(path=f"{OUT}/2_product.png", full_page=True)
    print("product detail + estimate: ok")

    # 4. Store: P&L, supply, forecast
    page.click("text=Мой магазин")
    expect(page.get_by_text("Прибыль").first).to_be_visible(timeout=15000)
    expect(page.get_by_text("[ДЕМО] Футболка базовая хлопок").first).to_be_visible(timeout=15000)
    page.wait_for_timeout(500)
    page.screenshot(path=f"{OUT}/3_store_pnl.png", full_page=True)
    page.click("text=Остатки и поставки")
    expect(page.get_by_text("Отгрузить")).to_be_visible(timeout=15000)
    page.wait_for_timeout(500)
    page.screenshot(path=f"{OUT}/4_store_supply.png", full_page=True)
    page.click("button:has-text('Прогноз')")
    expect(page.get_by_text("Ошибка WAPE")).to_be_visible(timeout=15000)
    page.wait_for_timeout(800)
    page.screenshot(path=f"{OUT}/5_store_forecast.png", full_page=True)
    print("store tabs: ok")

    # 5. Settings
    page.click("text=Настройки")
    expect(page.get_by_text("API-токен Wildberries")).to_be_visible(timeout=15000)
    expect(page.get_by_text("Себестоимость").first).to_be_visible()
    page.wait_for_timeout(500)
    page.screenshot(path=f"{OUT}/6_settings.png", full_page=True)
    print("settings: ok")
    b.close()

real = [e for e in errors if not any(c in e for c in ("503", "422", "401", "404"))]  # expected error responses
print("console errors:", real or "none")
sys.exit(1 if real else 0)
