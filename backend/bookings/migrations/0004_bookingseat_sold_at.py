from django.db import migrations, models

FILL = """
UPDATE bookings_bookingseat SET sold_at = bookings_booking.paid_at
FROM bookings_booking
WHERE bookings_booking.id = bookings_bookingseat.booking_id AND bookings_booking.paid_at IS NOT NULL
"""


class Migration(migrations.Migration):
    dependencies = [("bookings", "0003_report_indexes")]
    operations = [
        migrations.AddField("bookingseat", "sold_at", models.DateTimeField(null=True)),
        migrations.RunSQL(FILL, migrations.RunSQL.noop),
        migrations.AddIndex(
            "bookingseat",
            models.Index(
                condition=models.Q(("active", True), ("sold_at__isnull", False)),
                fields=["section", "sold_at"],
                name="seat_sales",
            ),
        ),
    ]
