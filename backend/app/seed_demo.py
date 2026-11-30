"""Demo data for local runs: `python -m app.seed_demo` (idempotent; only when DEMO_MODE=true).

Everything here is SYNTHETIC and clearly marked: the demo user and its seller account have is_demo=True (the UI
shows a «Демо-данные» banner), demo product names start with «[ДЕМО]», and demo nmIds are 12-digit numbers far
outside WB's current id range, so they can never collide with real products.
"""

import math
import random
from datetime import UTC, date, datetime, timedelta

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import get_sessionmaker
from app.models import (
    AdSpend,
    CostPrice,
    FinanceRow,
    Product,
    ReviewEvent,
    SellerAccount,
    SellerOrder,
    SellerSale,
    SellerStock,
    Snapshot,
    TrackedProduct,
    User,
)
from app.security import hash_password

DEMO_EMAIL = "demo@example.com"
DEMO_PASSWORD = "demo-password"
NM_BASE = 900_000_000_000

SKUS = [  # (suffix, title, subject, price ₽, cost ₽, orders/day, weekend factor, stock)
    (1, "Футболка базовая хлопок", "Футболки", 890, 310, 14.0, 1.3, 260),
    (2, "Худи оверсайз", "Худи", 2490, 980, 6.0, 1.4, 35),
    (3, "Носки набор 5 пар", "Носки", 590, 150, 22.0, 1.2, 1400),
    (4, "Шапка вязаная", "Шапки", 990, 330, 4.0, 1.1, 0),
    (5, "Термобельё комплект", "Термобелье", 1990, 1250, 1.5, 1.0, 120),
]
PUBLIC = [  # (suffix, title, subject_root, written reviews/day, written share, price ₽)
    (101, "Платье трикотажное миди", "Одежда", 6.0, 0.28, 2290),
    (102, "Кроссовки беговые", "Обувь", 2.5, 0.35, 4590),
]


def _wipe(s: Session, user: User) -> None:
    acc_ids = list(s.scalars(select(SellerAccount.id).where(SellerAccount.user_id == user.id)))
    for model in (SellerOrder, SellerSale, SellerStock, FinanceRow, AdSpend):
        s.execute(delete(model).where(model.account_id.in_(acc_ids)))
    s.execute(delete(CostPrice).where(CostPrice.user_id == user.id))
    # Only 12-digit ids starting with 9000000 (never real WB ids).
    s.execute(delete(Product).where(Product.external_id.like("9000000%"), func.length(Product.external_id) == 12))


def seed(session: Session, today: date | None = None, rnd: random.Random | None = None) -> User:
    rnd = rnd or random.Random(42)
    today = today or datetime.now(UTC).date()
    user = session.scalar(select(User).where(User.email == DEMO_EMAIL))
    if user is not None and not user.is_demo:
        raise SystemExit(f"{DEMO_EMAIL} belongs to a real (non-demo) account; refusing to overwrite it.")
    if user is None:
        user = User(email=DEMO_EMAIL, password_hash=hash_password(DEMO_PASSWORD), is_demo=True, tax_percent=6)
        session.add(user)
        session.flush()
    _wipe(session, user)
    acc = session.scalar(select(SellerAccount).where(SellerAccount.user_id == user.id))
    if acc is None:
        acc = SellerAccount(user_id=user.id, marketplace="wb", token_encrypted="demo", token_hint="…demo",
                            is_demo=True, status="ok", sync_state={})
        session.add(acc)
    acc.is_demo, acc.status, acc.last_sync_at = True, "ok", datetime.now(UTC)
    acc.sync_state = {k: {"ok": True, "rows": 0, "at": datetime.now(UTC).isoformat(), "error": None}
                      for k in ("orders", "sales", "stocks", "finance", "ads")}
    session.flush()

    rrd = 1
    for sfx, title, subject, price, cost, rate, weekend, stock in SKUS:
        nm = NM_BASE + sfx
        session.add(CostPrice(user_id=user.id, nm_id=nm, valid_from=today - timedelta(days=120), cost_minor=cost * 100))
        for back in range(90, 0, -1):
            d = today - timedelta(days=back)
            trend = 1 + 0.25 * math.sin(back / 14)
            lam = rate * trend * (weekend if d.weekday() >= 5 else 1.0)
            n = max(0, int(rnd.gauss(lam, math.sqrt(lam))))
            wh_pool = ["Склад WB РФ"] * 8 + ["Казань", "Краснодар"]
            for j in range(n):
                ts = datetime(d.year, d.month, d.day, rnd.randint(6, 20), rnd.randint(0, 59), tzinfo=UTC)
                cancel = rnd.random() < 0.05
                session.add(SellerOrder(account_id=acc.id, srid=f"demo-{nm}-{d}-{j}", date=ts, nm_id=nm,
                                        vendor_code=f"DEMO-{sfx}", warehouse=rnd.choice(wh_pool), region="Московская",
                                        price_with_disc_minor=price * 100, is_cancel=cancel, last_change=ts))
                if cancel or rnd.random() > 0.82:  # ~82% buyout
                    continue
                sale_day = d + timedelta(days=rnd.randint(2, 6))
                if sale_day >= today:
                    continue
                returned = rnd.random() < 0.04
                for_pay = int(price * 100 * 0.76)
                session.add(SellerSale(account_id=acc.id, sale_id=f"S-demo-{nm}-{d}-{j}", srid=f"demo-{nm}-{d}-{j}",
                                       date=ts + timedelta(days=4), nm_id=nm, warehouse="Склад WB РФ", is_return=False,
                                       price_with_disc_minor=price * 100, for_pay_minor=for_pay, last_change=ts))
                common = dict(account_id=acc.id, report_id=1, rr_date=sale_day, sale_dt=ts + timedelta(days=4),
                              nm_id=nm, vendor_code=f"DEMO-{sfx}", title=f"[ДЕМО] {title}", subject=subject,
                              brand="Демо", office="Коледино", commission_percent=24.5)
                session.add(FinanceRow(rrd_id=rrd, doc_type="Продажа", operation="Продажа", quantity=1,
                                       retail_price_with_disc_minor=price * 100, retail_amount_minor=price * 100,
                                       for_pay_minor=for_pay, acquiring_minor=int(price * 100 * 0.015), **common))
                rrd += 1
                session.add(FinanceRow(rrd_id=rrd, doc_type="", operation="Логистика", delivery_count=1,
                                       logistics_minor=rnd.randint(5500, 9000), **common))
                rrd += 1
                if returned:
                    session.add(FinanceRow(rrd_id=rrd, doc_type="Возврат", operation="Возврат", quantity=1,
                                           retail_amount_minor=price * 100, for_pay_minor=for_pay, **common))
                    rrd += 1
            if back % 7 == 0:
                session.add(FinanceRow(account_id=acc.id, rrd_id=rrd, rr_date=d, nm_id=nm, doc_type="",
                                       operation="Хранение", storage_minor=int(stock * 15 + 500)))
                rrd += 1
            if sfx in (1, 2) and back <= 30:
                session.add(AdSpend(account_id=acc.id, day=d, advert_id=70000 + sfx, nm_id=nm,
                                    spend_minor=rnd.randint(30_000, 90_000)))
        if stock:
            session.add(SellerStock(account_id=acc.id, day=today, nm_id=nm, warehouse="Склад WB РФ",
                                    quantity=int(stock * 0.8), in_way_from_client=3))
            session.add(SellerStock(account_id=acc.id, day=today, nm_id=nm, warehouse="Казань",
                                    quantity=stock - int(stock * 0.8), in_way_from_client=0))
    # Account-level penalty without nmId (shows the "unallocated" bucket)
    session.add(FinanceRow(account_id=acc.id, rrd_id=rrd, rr_date=today - timedelta(days=10), doc_type="",
                           operation="Штраф", penalty_minor=150_000))

    for sfx, title, subject_root, per_day, share, price in PUBLIC:
        nm = NM_BASE + sfx
        p = Product(marketplace="wb", external_id=str(nm), group_id=str(nm + 5_000_000), name=f"[ДЕМО] {title}",
                    brand="Демо-бренд", subject=title.split()[0], subject_root=subject_root, seller_name="ДЕМО ООО",
                    seller_id="0", meta_updated_at=datetime.now(UTC), price_backfilled=True,
                    reviews_covered_since=datetime.now(UTC) - timedelta(days=60),
                    reviews_fetched_at=datetime.now(UTC), written_review_share=share)
        session.add(p)
        session.flush()
        session.add(TrackedProduct(user_id=user.id, product_id=p.id))
        count = 4000
        for back in range(60, -1, -1):
            d = today - timedelta(days=back)
            n_written = max(0, int(rnd.gauss(per_day, math.sqrt(per_day))))
            for j in range(n_written):
                created = datetime(d.year, d.month, d.day, 12, tzinfo=UTC) + timedelta(minutes=j)
                session.add(ReviewEvent(product_id=p.id, review_id=f"demo-{nm}-{d}-{j}", created_at=created,
                                        stars=rnd.choice([5, 5, 5, 5, 4, 4, 3, 1])))
            count += int(n_written / share)
            ts = datetime(d.year, d.month, d.day, 3, 17, tzinfo=UTC)
            session.add(Snapshot(product_id=p.id, ts=ts, source="server", rating=round(4.6 + rnd.random() * 0.2, 2),
                                 review_count=count))
            if back % 3 == 0:
                session.add(Snapshot(product_id=p.id, ts=ts + timedelta(hours=9), source="extension",
                                     price_minor=int(price * 100 * (0.9 + 0.2 * rnd.random())), currency="RUB",
                                     old_price_minor=price * 250))
    session.flush()
    counts = {
        "orders": session.scalar(select(func.count()).select_from(SellerOrder).where(SellerOrder.account_id == acc.id)),
        "sales": session.scalar(select(func.count()).select_from(SellerSale).where(SellerSale.account_id == acc.id)),
        "stocks": session.scalar(select(func.count()).select_from(SellerStock).where(SellerStock.account_id == acc.id)),
        "finance": session.scalar(select(func.count()).select_from(FinanceRow).where(FinanceRow.account_id == acc.id)),
        "ads": session.scalar(select(func.count()).select_from(AdSpend).where(AdSpend.account_id == acc.id)),
    }
    acc.sync_state = {k: {"ok": True, "rows": int(v or 0), "at": datetime.now(UTC).isoformat(), "error": None}
                      for k, v in counts.items()}
    session.commit()
    return user


def main() -> None:
    if not get_settings().demo_mode:
        raise SystemExit("DEMO_MODE is not enabled; refusing to seed demo data.")
    with get_sessionmaker()() as s:
        u = seed(s)
        print(f"Demo data ready. Login: {u.email} / {DEMO_PASSWORD}")


if __name__ == "__main__":
    main()
