# Dozzle Configuration Directory

Dozzle runs with `DOZZLE_NO_ANALYTICS=true` and `DOZZLE_ENABLE_ACTIONS=false`, mounting `/var/run/docker.sock` as read-only and persisting UI preferences in the bind-mounted `unoQ_docker/dozzle/data` directory (`/data`).

If authentication (`users.yml`) is added later for non-loopback access, store it outside Git and never commit credentials or tokens.
