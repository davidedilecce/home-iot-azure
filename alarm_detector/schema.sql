CREATE TABLE IF NOT EXISTS public.alarms (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    gateway_id text NOT NULL,
    sensor_key text NOT NULL,
    alarm_type text NOT NULL,
    observed_value jsonb NOT NULL,
    event_time timestamptz NOT NULL,
    source_partition_id text NOT NULL,
    source_sequence_number bigint NOT NULL,
    source_received_at timestamptz NOT NULL,
    opened_at timestamptz NOT NULL DEFAULT now(),
    status text NOT NULL DEFAULT 'open',
    acknowledged_at timestamptz,
    closed_at timestamptz,
    CHECK (status IN ('open', 'acknowledged', 'closed')),
    CHECK ((status = 'closed') = (closed_at IS NOT NULL)),
    CHECK (status <> 'acknowledged' OR acknowledged_at IS NOT NULL),
    CHECK (status <> 'open' OR acknowledged_at IS NULL)
);

ALTER TABLE public.alarms
    ADD COLUMN IF NOT EXISTS source_partition_id text,
    ADD COLUMN IF NOT EXISTS source_sequence_number bigint,
    ADD COLUMN IF NOT EXISTS source_received_at timestamptz;

CREATE UNIQUE INDEX IF NOT EXISTS alarms_one_active_per_gateway_type
    ON public.alarms (gateway_id, alarm_type)
    WHERE closed_at IS NULL;

CREATE UNIQUE INDEX IF NOT EXISTS alarms_one_per_source_event
    ON public.alarms (gateway_id, alarm_type, source_partition_id, source_sequence_number, source_received_at);
