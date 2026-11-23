import os
from pathlib import Path

import clickhouse_connect


def create_clickhouse_client(configuration_dir: Path):
    ca_cert = os.getenv("CLICKHOUSE_CA_CERT")
    if ca_cert:
        ca_cert = str(configuration_dir / ca_cert)

    return clickhouse_connect.get_client(
        host=os.environ["CLICKHOUSE_HOST"],
        port=int(os.getenv("CLICKHOUSE_PORT", "8443")),
        database=os.getenv("CLICKHOUSE_DATABASE", "home_iot"),
        username=os.environ["CLICKHOUSE_USER"],
        password=os.environ["CLICKHOUSE_PASSWORD"],
        secure=True,
        ca_cert=ca_cert or None,
        autogenerate_session_id=False,
        connect_timeout=10,
        send_receive_timeout=30,
    )
