import django.db.models.deletion
from django.db import migrations, models

FILL = """
UPDATE bookings_bookingseat SET section_id = catalog_row.section_id
FROM catalog_seat JOIN catalog_row ON catalog_row.id = catalog_seat.row_id
WHERE catalog_seat.id = bookings_bookingseat.seat_id
"""


class Migration(migrations.Migration):
    """Adds and fills the column. 0003 makes it required: PostgreSQL refuses both in one transaction."""

    dependencies = [("bookings", "0001_initial"), ("catalog", "0003_section_seat_count")]
    operations = [
        migrations.AddField(
            "bookingseat",
            "section",
            models.ForeignKey(
                null=True,
                db_index=False,
                on_delete=django.db.models.deletion.PROTECT,
                related_name="+",
                to="catalog.section",
            ),
        ),
        migrations.RunSQL(FILL, migrations.RunSQL.noop),
    ]
