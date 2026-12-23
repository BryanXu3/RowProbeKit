"""独立进程中的 Oscar 客户订单历史。仅在 open_shop 时加载可选依赖。"""

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from secrets import token_hex
from time import perf_counter

EPOCH = datetime(2010, 12, 1, tzinfo=UTC)


class Shop:
    def __init__(self, users, *, boot_seconds, migrate_seconds, load_seconds):
        self._users = users
        self.boot_seconds = boot_seconds
        self.migrate_seconds = migrate_seconds
        self.load_seconds = load_seconds
        self.lookups = self.selects = 0

    def _count(self, execute, sql, params, many, context):
        if sql.lstrip().upper().startswith("SELECT "):
            self.selects += 1
        return execute(sql, params, many, context)

    def lookup(self, buyer: str, rank: int) -> tuple[str, int]:
        """查询该客户的第 rank 笔订单，最新一笔为 1。"""
        from django.db import connection
        from django.test import RequestFactory
        from oscar.apps.customer.views import OrderHistoryView

        self.lookups += 1
        if buyer not in self._users or type(rank) is not int or rank < 1:
            raise LookupError("无对应订单")
        with connection.execute_wrapper(self._count):
            request = RequestFactory().get("/accounts/orders/")
            request.user = self._users[buyer]
            view = OrderHistoryView()
            view.setup(request)
            view.form = view.form_class()  # 对应 Oscar 未指定搜索条件的 GET
            orders = view.get_queryset().order_by("-date_placed")
            try:
                number, total = orders.values_list("number", "total_incl_tax")[rank - 1]
            except IndexError:
                raise LookupError("无对应订单") from None
            return number, int(total * 100)


def open_shop(rows: list[dict]) -> Shop:
    """每个新进程建一次内存库，迁移和导入结束后只读。"""
    started = perf_counter()
    import django
    from django.conf import settings

    if settings.configured:
        raise RuntimeError("请在未配置 Django 的独立进程中运行 Oscar 示例")
    from oscar import INSTALLED_APPS, defaults

    settings.configure(
        SECRET_KEY=token_hex(),
        INSTALLED_APPS=INSTALLED_APPS,
        DATABASES={
            "default": {
                "ENGINE": "django.db.backends.sqlite3",
                "NAME": ":memory:",
                "OPTIONS": {"init_command": "PRAGMA temp_store=MEMORY"},
            }
        },
        HAYSTACK_CONNECTIONS={"default": {"ENGINE": "haystack.backends.simple_backend.SimpleEngine"}},
        TIME_ZONE="UTC",
        USE_TZ=True,
        SITE_ID=1,
        **{key: value for key, value in vars(defaults).items() if key.startswith("OSCAR_")},
    )
    django.setup()
    from django.contrib.auth import get_user_model
    from django.core.management import call_command
    from django.db import connection
    from oscar.apps.order.models import Order

    ready = perf_counter()
    call_command("migrate", verbosity=0, interactive=False)
    migrated = perf_counter()
    user_model = get_user_model()
    buyers = sorted({row["buyer"] for row in rows})
    users = user_model.objects.bulk_create([user_model(username=name, password="!") for name in buyers])
    by_name = {user.username: user for user in users}
    orders = []
    for row in rows:
        total = Decimal(row["pence"]).scaleb(-2)
        orders.append(
            Order(
                user=by_name[row["buyer"]],
                number=row["order"],
                date_placed=EPOCH + timedelta(minutes=row["minute"]),
                currency="GBP",
                total_incl_tax=total,
                total_excl_tax=total,  # 输入无税额拆分，查询只使用含税总额。
            )
        )
    Order.objects.bulk_create(orders)
    with connection.cursor() as cursor:
        cursor.execute("PRAGMA query_only=ON")
        if cursor.execute("PRAGMA query_only").fetchone() != (1,):
            raise RuntimeError("未能将 SQLite 内存库转为只读")
    return Shop(
        by_name,
        boot_seconds=ready - started,
        migrate_seconds=migrated - ready,
        load_seconds=perf_counter() - migrated,
    )
