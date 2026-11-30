import os
from pathlib import Path

import clickhouse_connect


def create_clickhouse_client():
    configured_ca = os.getenv("CLICKHOUSE_CA_CERT")
    ca_cert = Path(__file__).parent / (configured_ca or "clickhouse-ca.crt")
    if configured_ca and not ca_cert.is_file():
        raise FileNotFoundError(f"CLICKHOUSE_CA_CERT is missing: {ca_cert}")

    return clickhouse_connect.get_client(
        host=os.environ["CLICKHOUSE_HOST"],
        port=int(os.getenv("CLICKHOUSE_PORT", "8443")),
        database=os.getenv("CLICKHOUSE_DATABASE", "home_iot"),
        username=os.environ["CLICKHOUSE_USER"],
        password=os.environ["CLICKHOUSE_PASSWORD"],
        secure=True,
        ca_cert=str(ca_cert) if ca_cert.is_file() else None,
        autogenerate_session_id=False,
        connect_timeout=10,
        send_receive_timeout=30,
    )
