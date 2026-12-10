# InfluxDB 2.x Configuration Directory

InfluxDB 2.x initializes its runtime configuration (`/etc/influxdb2/influx-configs`) inside this bind-mounted directory (`unoQ_docker/influxdb/config`) on first startup using `DOCKER_INFLUXDB_INIT_*` environment variables defined in `unoQ_docker/compose/.env`.

Runtime database files and credentials are ignored by `.gitignore` and must never be committed to Git.
