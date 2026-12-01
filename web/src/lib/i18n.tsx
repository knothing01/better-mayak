"use client";

import { createContext, useCallback, useContext, type ReactNode } from "react";
import { useStored, writeStored } from "./storage";

export type Locale = "ru" | "en";

const ru = {
  "app.name": "Better Mayak",
  "nav.products": "Товары",
  "nav.store": "Мой магазин",
  "nav.settings": "Настройки",
  "nav.logout": "Выйти",
  "demo.banner": "Демо-данные: все цифры в этом аккаунте синтетические.",
  "auth.login": "Вход",
  "auth.register": "Регистрация",
  "auth.email": "Email",
  "auth.password": "Пароль",
  "auth.submit.login": "Войти",
  "auth.submit.register": "Создать аккаунт",
  "auth.noAccount": "Нет аккаунта?",
  "auth.haveAccount": "Уже есть аккаунт?",
  "auth.passwordHint": "Минимум 8 символов",
  "products.lookup.title": "Анализ товара",
  "products.lookup.placeholder": "Артикул WB или ссылка на товар",
  "products.lookup.submit": "Анализировать",
  "products.tracked": "Отслеживаемые товары",
  "products.empty": "Пока нет отслеживаемых товаров. Вставьте артикул или ссылку выше.",
  "products.track": "Отслеживать",
  "products.untrack": "Не отслеживать",
  "products.tracking": "Отслеживается",
  "products.open": "Открыть",
  "products.rating": "Рейтинг",
  "products.reviews": "Оценки",
  "products.price": "Цена",
  "products.seller": "Продавец",
  "products.brand": "Бренд",
  "products.category": "Категория",
  "products.inn": "ИНН",
  "products.velocity": "Новых оценок в день",
  "products.writtenReviews30": "Отзывов с текстом за 30 дней",
  "products.noPrice": "Нет данных",
  "products.priceNote":
    "Текущую цену WB показывает только в браузере; сервер её не получает. Цену можно внести вручную — она попадёт в историю. Архив цен WB заканчивается 20.09.2026.",
  "products.manualPrice": "Цена на WB сейчас, ₽",
  "products.charts.ratings": "Число оценок",
  "products.charts.reviewsDaily": "Отзывы с текстом по дням",
  "products.charts.price": "Цена, ₽",
  "products.coverage": "Отзывы учтены полностью с",
  "products.openOnWb": "Открыть на WB",
  "estimate.title": "Продажи за период",
  "estimate.badge": "оценка",
  "estimate.units": "Выкупы, шт.",
  "estimate.revenue": "Выручка, ₽",
  "estimate.from": "С",
  "estimate.to": "По",
  "estimate.price": "Цена для расчёта, ₽",
  "estimate.pricePlaceholder": "по умолчанию — последняя известная",
  "estimate.calc": "Рассчитать",
  "estimate.confidence": "Уверенность",
  "estimate.conf.low": "низкая",
  "estimate.conf.medium": "средняя",
  "estimate.method": "Метод",
  "estimate.method.written_reviews": "отзывы с текстом ÷ доля текстовых отзывов ÷ доля покупателей, ставящих оценку",
  "estimate.method.rating_count_growth": "прирост числа оценок ÷ доля покупателей, ставящих оценку",
  "estimate.warn.period_not_fully_covered": "Период покрыт данными не полностью — реальные продажи, вероятно, выше.",
  "estimate.warn.no_price": "Цена неизвестна — укажите цену, чтобы получить выручку.",
  "estimate.warn.written_share_unknown": "Доля текстовых отзывов неизвестна — использовано допущение 30%.",
  "estimate.disclaimer":
    "Точные продажи конкурентов WB не публикует с сентября 2025. Это оценка по публичным отзывам; диапазон честно показывает неопределённость.",
  "store.title": "Мой магазин",
  "store.notConnected": "Подключите API-токен WB в настройках, чтобы увидеть P&L, остатки и прогноз.",
  "store.goSettings": "Перейти в настройки",
  "store.period": "Период",
  "store.tab.pnl": "P&L и юнит-экономика",
  "store.tab.supply": "Остатки и поставки",
  "store.tab.forecast": "Прогноз",
  "store.lastSync": "Данные обновлены",
  "store.revenue": "Выручка",
  "store.payout": "К перечислению",
  "store.wbFee": "Комиссия WB (с эквайрингом)",
  "store.logistics": "Логистика",
  "store.storage": "Хранение",
  "store.acceptance": "Приёмка",
  "store.penalties": "Штрафы",
  "store.deductions": "Удержания",
  "store.additional": "Доплаты",
  "store.ads": "Реклама",
  "store.cogs": "Себестоимость",
  "store.tax": "Налог",
  "store.profit": "Прибыль",
  "store.margin": "Маржа",
  "store.roi": "ROI",
  "store.units": "Продано (нетто)",
  "store.avgPrice": "Ср. цена",
  "store.logisticsPerUnit": "Логистика/ед.",
  "store.profitPerUnit": "Прибыль/ед.",
  "store.buyout": "Выкуп",
  "store.abc": "ABC",
  "store.sku": "Товар",
  "store.unallocated": "Без привязки к товару (хранение, штрафы, удержания)",
  "store.missingCost": "Не указана себестоимость для {n} товаров — прибыль завышена.",
  "store.supply.target": "Запас, дней",
  "store.supply.lead": "Срок поставки, дней",
  "store.supply.stock": "Остаток",
  "store.supply.demand": "Спрос/день",
  "store.supply.daysLeft": "Хватит на, дн.",
  "store.supply.send": "Отгрузить",
  "store.supply.status": "Статус",
  "store.supply.status.out": "Нет в наличии",
  "store.supply.status.critical": "Критично",
  "store.supply.status.low": "Мало",
  "store.supply.status.ok": "Норма",
  "store.supply.status.overstock": "Избыток",
  "store.supply.status.no_demand": "Нет спроса",
  "store.supply.note":
    "С августа 2026 WB показывает российские остатки одним пулом «Склад WB РФ». Разбивка по складам — по тому, откуда отгружались заказы за 28 дней.",
  "store.forecast.sku": "Товар",
  "store.forecast.all": "Все товары",
  "store.forecast.history": "Заказы",
  "store.forecast.forecast": "Прогноз",
  "store.forecast.wape": "Ошибка WAPE на ваших данных (последние 14 дней)",
  "store.forecast.naive": "у наивного прогноза",
  "store.forecast.bias": "Смещение, шт./день",
  "store.forecast.tooShort": "Мало истории для проверки качества (нужно ≥ 28 дней).",
  "settings.title": "Настройки",
  "settings.wb.title": "API-токен Wildberries",
  "settings.wb.help":
    "Создайте токен в кабинете продавца: Настройки → Доступ к API. Нужны категории: Статистика, Финансы, Аналитика, Продвижение (только чтение). Токен хранится в зашифрованном виде.",
  "settings.wb.connect": "Подключить",
  "settings.wb.sync": "Синхронизировать сейчас",
  "settings.wb.disconnect": "Отключить и удалить данные",
  "settings.wb.confirmDisconnect": "Удалить токен и все загруженные данные магазина?",
  "settings.wb.connected": "Подключено",
  "settings.wb.status": "Статус",
  "settings.tax.title": "Налог для P&L",
  "settings.tax.help": "Процент от выручки, например 6 для УСН «Доходы». 0 — не учитывать.",
  "settings.save": "Сохранить",
  "settings.saved": "Сохранено",
  "settings.costs.title": "Себестоимость",
  "settings.costs.help":
    "CSV: колонки «Артикул WB» или «Артикул продавца», «Себестоимость» и необязательно «Дата» (с какой даты действует). Разделитель ; или ,",
  "settings.costs.upload": "Загрузить CSV",
  "settings.costs.imported": "Импортировано: {n}",
  "settings.consent.title": "Обучение модели оценки продаж",
  "settings.consent.text":
    "Разрешаю использовать обезличенные агрегированные данные моего магазина (продажи и рост оценок по категориям) для калибровки оценки продаж. Данные о конкретных товарах и магазине не раскрываются.",
  "settings.lang": "Язык интерфейса",
  "common.loading": "Загрузка…",
  "common.error": "Ошибка",
  "common.save": "Сохранить",
  "common.days": "дн.",
  "common.never": "никогда",
  "common.source": "Источник",
  "err.not_authenticated": "Нужно войти",
  "err.invalid_credentials": "Неверный email или пароль",
  "err.email_taken": "Этот email уже зарегистрирован",
  "err.invalid_product_ref": "Не похоже на артикул или ссылку WB",
  "err.product_not_found": "Товар не найден на WB",
  "err.marketplace_unavailable": "WB сейчас не отвечает, попробуйте позже",
  "err.tracking_limit_reached": "Достигнут лимит отслеживаемых товаров",
  "err.secrets_key_not_configured": "Сервер не настроен для хранения токенов (SECRETS_KEY)",
  "err.invalid_token_format": "Неверный формат токена",
  "err.demo_account": "Это демо-аккаунт",
  "err.network": "Сервер недоступен",
  "err.server_error": "Сервер не успел ответить или произошла ошибка. Попробуйте ещё раз — повторный запрос обычно быстрее.",
};

type Dict = typeof ru;
export type MsgKey = keyof Dict;

const en: Partial<Dict> = {
  "nav.products": "Products",
  "nav.store": "My store",
  "nav.settings": "Settings",
  "nav.logout": "Log out",
  "demo.banner": "Demo data: every number in this account is synthetic.",
  "auth.login": "Log in",
  "auth.register": "Sign up",
  "auth.password": "Password",
  "auth.submit.login": "Log in",
  "auth.submit.register": "Create account",
  "products.lookup.title": "Analyze a product",
  "products.lookup.placeholder": "WB article or product link",
  "products.lookup.submit": "Analyze",
  "products.tracked": "Tracked products",
  "estimate.title": "Sales for a period",
  "estimate.badge": "estimate",
  "store.title": "My store",
  "settings.title": "Settings",
};

const dicts: Record<Locale, Partial<Dict>> = { ru, en };

type Ctx = { locale: Locale; setLocale: (l: Locale) => void; t: (k: MsgKey, vars?: Record<string, string | number>) => string };
const I18nContext = createContext<Ctx | null>(null);

export function I18nProvider({ children }: { children: ReactNode }) {
  const saved = useStored("locale");
  const locale: Locale = saved === "en" ? "en" : "ru";
  const setLocale = useCallback((l: Locale) => writeStored("locale", l), []);
  const t = useCallback(
    (k: MsgKey, vars?: Record<string, string | number>) => {
      let s = dicts[locale][k] ?? ru[k] ?? k;
      if (vars) for (const [name, v] of Object.entries(vars)) s = s.replace(`{${name}}`, String(v));
      return s;
    },
    [locale],
  );
  return <I18nContext.Provider value={{ locale, setLocale, t }}>{children}</I18nContext.Provider>;
}

export function useI18n(): Ctx {
  const c = useContext(I18nContext);
  if (!c) throw new Error("useI18n outside I18nProvider");
  return c;
}

export function errorText(t: Ctx["t"], code: string): string {
  const key = `err.${code}` as MsgKey;
  const s = t(key);
  return s === key ? code : s;
}
