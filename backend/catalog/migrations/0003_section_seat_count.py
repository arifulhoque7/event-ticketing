from django.db import migrations, models

FILL = """
UPDATE catalog_section SET seat_count = counted.seats
FROM (
    SELECT section_id, count(*) AS seats
    FROM catalog_row JOIN catalog_seat ON catalog_seat.row_id = catalog_row.id
    GROUP BY section_id
) AS counted
WHERE counted.section_id = catalog_section.id
"""


class Migration(migrations.Migration):
    dependencies = [("catalog", "0002_event_seat_version")]
    operations = [
        migrations.AddField("section", "seat_count", models.PositiveIntegerField(default=0)),
        migrations.RunSQL(FILL, migrations.RunSQL.noop),
    ]
