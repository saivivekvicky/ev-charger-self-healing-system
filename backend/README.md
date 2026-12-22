# EV Charger Backend Database Guide

## Charger Management API Overview

Charger management endpoints are exposed under `/api/v1/chargers` and support:
- Charger registration
- Charger listing with filters, search, pagination, and sorting
- Charger retrieval by id or charger code
- Safe profile updates
- Protected delete (blocked if historical telemetry/fault/recovery/prediction data exists)
- Fleet statistics derived directly from database records

These APIs use:
- SQLAlchemy transactions
- Service-layer business logic (`app/services/charger_service.py`)
- Pydantic validation (`app/schemas/charger.py`)
- FastAPI route handlers (`app/api/v1/chargers.py`)

## Charger Endpoints

- `POST /api/v1/chargers` - Register charger
- `GET /api/v1/chargers` - List chargers
- `GET /api/v1/chargers/statistics` - Fleet statistics
- `GET /api/v1/chargers/{charger_id}` - Get charger by id
- `GET /api/v1/chargers/code/{charger_code}` - Get charger by code
- `PUT /api/v1/chargers/{charger_id}` - Update charger profile fields
- `DELETE /api/v1/chargers/{charger_id}` - Delete charger (only without dependent records)

## Request and Response Examples

### Register Charger

Request:

```json
{
   "charger_code": "EV-CH-0001",
   "charger_name": "Main Plaza Charger",
   "location": "Bengaluru Hub A",
   "latitude": 12.9716,
   "longitude": 77.5946,
   "charger_type": "DC_FAST",
   "maximum_power_kw": 120.0,
   "status": "OFFLINE",
   "health_score": 100.0
}
```

Response (`201`):

```json
{
   "id": 1,
   "charger_code": "EV-CH-0001",
   "charger_name": "Main Plaza Charger",
   "location": "Bengaluru Hub A",
   "latitude": 12.9716,
   "longitude": 77.5946,
   "charger_type": "DC_FAST",
   "maximum_power_kw": 120.0,
   "status": "OFFLINE",
   "health_score": 100.0,
   "last_heartbeat": "2026-12-18T00:00:00+00:00",
   "created_at": "2026-12-18T00:00:00+00:00",
   "updated_at": "2026-12-18T00:00:00+00:00"
}
```

### Charger List Response Shape

```json
{
   "items": [],
   "total": 0,
   "page": 1,
   "page_size": 10,
   "total_pages": 0
}
```

## Swagger Usage

Run the API and open:
- `http://127.0.0.1:8000/docs`

In Swagger UI you can:
- Expand **Chargers** tag
- Test all charger endpoints interactively
- Review request schemas and response models
- Review endpoint descriptions and expected HTTP status codes

## Telemetry Architecture

Telemetry flow:
1. `POST /api/v1/telemetry` receives one reading.
2. Reading is validated and persisted in `telemetry` table.
3. Charger heartbeat is updated (`chargers.last_heartbeat`).
4. Deterministic health evaluation recalculates `health_score` and `status`.

Core modules:
- `app/services/telemetry_service.py`
- `app/services/charger_health_service.py`
- `app/api/v1/telemetry.py`

## AI Fault Detection and Diagnosis Engine (Prompt 05)

The backend includes a modular AI engine for automated charger fault analysis.

### High-level workflow

1. Telemetry is ingested through `POST /api/v1/telemetry`.
2. Latest historical context is transformed into ML-ready features.
3. Isolation Forest anomaly detection scores operational abnormality.
4. Rule-based classification determines physical fault type candidates.
5. Hybrid logic computes severity, confidence, and diagnosis metadata.
6. Fault incidents are persisted with dedup and lifecycle management.

### Core AI modules

- `app/ai_engine/feature_engineering.py`
   - Builds feature vectors from recent telemetry windows.
- `app/ai_engine/anomaly_detector.py`
   - Isolation Forest model wrapper (train/infer/save/load).
- `app/ai_engine/fault_classifier.py`
   - Explainable rule-based physical fault classification.
- `app/ai_engine/fault_diagnosis.py`
   - Root-cause hints and recommendation generation.
- `app/ai_engine/model_manager.py`
   - Central model lifecycle, status, and evaluation snapshot manager.
- `app/ai_engine/training_pipeline.py`
   - Historical telemetry preparation for model training/evaluation.
- `app/ai_engine/evaluation.py`
   - Precision/recall/F1/confusion-matrix helpers.

### AI services and APIs

- `app/services/ai_fault_detection_service.py`
   - End-to-end AI analysis and fault persistence logic.
- `app/services/ai_training_service.py`
   - Managed asynchronous model training orchestration.
- `app/api/v1/ai.py`
   - AI endpoints under `/api/v1/ai`.

### AI endpoints

- `POST /api/v1/ai/analyse/{charger_id}`
- `GET /api/v1/ai/faults`
- `GET /api/v1/ai/faults/{fault_id}`
- `GET /api/v1/ai/model/status`
- `POST /api/v1/ai/model/train`
- `GET /api/v1/ai/model/evaluation`

### Fault persistence behavior

- Active incidents are deduplicated by charger and fault type.
- Existing active faults are updated (confidence/severity/diagnostics) rather than duplicated.
- Faults are not resolved on a single normal reading.
- Auto-resolution occurs only after sustained normal readings (`AI_FAULT_CLEARANCE_NORMAL_READINGS`).
- AI failures do not block telemetry write-path persistence.

### Model behavior and limitations

- Isolation Forest is unsupervised and indicates anomaly patterns, not guaranteed physical root cause.
- Physical fault type selection remains rule-driven for explainability and deterministic behavior.
- Evaluation metrics are computed from available labeled/synthetic validation sets and should be interpreted accordingly.
- Training is managed in background and is not triggered on every inference request.

### AI configuration keys

Set in `.env` (with defaults in `app/core/config.py`):

- `AI_ENABLED`
- `AI_MODEL_DIR`
- `AI_MODEL_FILENAME`
- `AI_MODEL_RANDOM_STATE`
- `AI_MODEL_CONTAMINATION`
- `AI_MODEL_N_ESTIMATORS`
- `AI_MODEL_MAX_SAMPLES`
- `AI_MODEL_RETRAIN_MIN_ROWS`
- `AI_FAULT_CLEARANCE_NORMAL_READINGS`

## Automated Self-Healing and Recovery Engine (Prompt 06)

The backend now includes an automated self-healing engine that executes simulated recovery actions for AI-detected faults and verifies outcomes using latest telemetry.

### Self-healing architecture

Telemetry ingestion and recovery flow:

1. `POST /api/v1/telemetry` persists readings.
2. AI service detects and persists/updates fault incidents.
3. Newly created eligible faults can auto-trigger recovery.
4. Recovery strategy is selected per fault type.
5. Simulated recovery attempt runs and is persisted.
6. Verification checks telemetry against fault-clearance thresholds.
7. Fault is marked resolved only when verification passes.

Core modules:

- `app/services/recovery_strategy_service.py`
   - Deterministic strategy selection for supported fault types.
- `app/services/recovery_execution_service.py`
   - Recovery orchestration, retries, verification, dedup prevention, persistence.
- `app/api/v1/recovery.py`
   - Recovery APIs under `/api/v1/recovery`.

### Supported recovery strategies

- `OVERHEATING` -> simulated cooling + temporary load reduction
- `LOW_VOLTAGE` -> simulated power supply stabilization
- `OVERCURRENT` -> simulated current limiting + controlled restart
- `COMMUNICATION_FAILURE` -> simulated communication reset + reconnection
- `POWER_FLUCTUATION` -> simulated power stabilization + system restart

These are simulation-only software actions and never send real hardware commands.

### Recovery lifecycle

Recovery actions use statuses:

- `PENDING`
- `IN_PROGRESS`
- `SUCCESS`
- `FAILED`

Persisted recovery metadata includes:

- Charger ID, fault ID
- Strategy (`action_type`), description
- Attempt number, retry counters, max retries
- Started/completed timestamps
- Verification result and execution message
- Error details and trigger source (`AUTO` / `MANUAL`)

### Recovery verification behavior

Verification uses latest telemetry and existing health/AI thresholds. Examples:

- Overheating clears only if temperature drops below warning threshold.
- Low voltage clears only if voltage returns above warning-deviation threshold.
- Overcurrent clears only if current/power return to safe operating range.
- Communication failure clears only if heartbeat age is within timeout.
- Power fluctuation clears only if fluctuation falls below warning threshold.

Recovery is never marked successful without passing verification.

### Recovery endpoints

- `POST /api/v1/recovery/execute/{fault_id}`
- `GET /api/v1/recovery/actions`
- `GET /api/v1/recovery/actions/{action_id}`
- `POST /api/v1/recovery/verify/{action_id}`
- `GET /api/v1/recovery/charger/{charger_id}/history`

`GET /api/v1/recovery/actions` supports filters:

- `charger_id`
- `fault_id`
- `status`

### Recovery configuration keys

Set in `.env` (defaults in `app/core/config.py`):

- `RECOVERY_MAX_RETRIES`
- `RECOVERY_TIMEOUT_SECONDS`
- `RECOVERY_AUTO_TRIGGER_ENABLED`

### Swagger testing steps (recovery)

1. Open `http://127.0.0.1:8000/docs`.
2. Create charger using `POST /api/v1/chargers`.
3. Submit abnormal telemetry using `POST /api/v1/telemetry` (for example high temperature).
4. Confirm detected fault via `GET /api/v1/ai/faults`.
5. Trigger manual recovery with `POST /api/v1/recovery/execute/{fault_id}`.
6. Inspect attempts via `GET /api/v1/recovery/actions`.
7. Open one action via `GET /api/v1/recovery/actions/{action_id}`.
8. Trigger manual verification using `POST /api/v1/recovery/verify/{action_id}`.
9. View charger history via `GET /api/v1/recovery/charger/{charger_id}/history`.

## Monitoring, Analytics and System Performance (Prompt 07)

The backend includes a monitoring and analytics layer for charger health, availability, fault analytics, recovery analytics, telemetry trends, and dashboard summaries.

### Monitoring architecture

Core modules:

- `app/services/analytics_service.py`
   - Central analytics query orchestration with SQL aggregation.
- `app/api/v1/analytics.py`
   - Analytics API endpoints under `/api/v1/analytics`.
- `app/models/charger_status_history.py`
   - Historical status transition table used for reliable uptime/downtime metrics.

### Charger health calculation

Per charger, analytics combines:

- latest telemetry values
- current charger status
- active fault count
- latest recovery timestamp
- telemetry freshness checks

Health status labels:

- `HEALTHY`
- `WARNING`
- `CRITICAL`
- `OFFLINE`
- `RECOVERING`

Health score is derived from real persisted charger/telemetry/fault/recovery data (0-100). No random scoring is used.

Telemetry freshness is configurable using:

- `ANALYTICS_TELEMETRY_STALE_SECONDS`

### Uptime/downtime methodology

Availability metrics are computed from real status-transition history in `charger_status_history`:

- total monitoring duration
- uptime/downtime duration and percentages
- offline event count
- average and longest downtime

Reliable availability is only reported when status history exists for the requested period.

Historical reliability note:

- Reliable system uptime is available from the point at which status history records exist.
- Periods before recorded transitions are treated as not fully reliable for uptime analytics.

### Fault analytics

Fault analytics uses `faults` table data with filters by charger, fault type, severity, and date range.

Provided metrics include:

- total/active/resolved faults
- by-type and by-severity distributions
- most frequent fault type
- average resolution time
- recurrence count
- time-series fault trends

### Recovery analytics

Recovery analytics uses `recovery_actions` and linked fault metadata.

Provided metrics include:

- total attempts
- successful/failed/pending recoveries
- success/failure percentages
- average recovery duration
- total retries
- performance by fault type and charger
- time-series recovery trends

Success-rate calculations use final verified status per fault workflow.

### Telemetry analytics

Telemetry analytics uses SQL aggregations for:

- average/min/max voltage
- average/max current
- average/max power
- average/max temperature
- total energy delivered
- telemetry record count
- hourly/daily trend lines

Database-side aggregation is used to avoid loading full telemetry history into memory.

### Dashboard summary metrics

`GET /api/v1/analytics/dashboard` returns:

- charger fleet counts by status bands
- active and total faults
- recovery totals and success rate
- average charger health score
- total energy delivered
- system uptime percentage when reliable status history exists

### Analytics endpoints

Dashboard:

- `GET /api/v1/analytics/dashboard`

Charger health:

- `GET /api/v1/analytics/chargers/health`
- `GET /api/v1/analytics/chargers/{charger_id}/health`

Availability:

- `GET /api/v1/analytics/chargers/{charger_id}/availability`
- `GET /api/v1/analytics/availability/summary`

Fault analytics:

- `GET /api/v1/analytics/faults/summary`
- `GET /api/v1/analytics/faults/trends`
- `GET /api/v1/analytics/faults/by-charger`

Recovery analytics:

- `GET /api/v1/analytics/recovery/summary`
- `GET /api/v1/analytics/recovery/trends`
- `GET /api/v1/analytics/recovery/by-charger`

Telemetry analytics:

- `GET /api/v1/analytics/telemetry/{charger_id}/summary`
- `GET /api/v1/analytics/telemetry/{charger_id}/trends`

### Swagger testing steps (analytics)

1. Open `http://127.0.0.1:8000/docs`.
2. Create at least one charger using `POST /api/v1/chargers`.
3. Submit telemetry using `POST /api/v1/telemetry`.
4. Trigger/analyze faults through `POST /api/v1/ai/analyse/{charger_id}`.
5. Execute recovery if needed with `POST /api/v1/recovery/execute/{fault_id}`.
6. Call `GET /api/v1/analytics/dashboard`.
7. Call charger health endpoints.
8. Call availability endpoints with optional `start_time` and `end_time`.
9. Call fault and recovery summary/trend endpoints with filters.
10. Call telemetry summary/trend endpoints with `interval=hour` or `interval=day`.

### Example analytics response (dashboard)

```json
{
   "total_chargers": 12,
   "online_chargers": 8,
   "offline_chargers": 2,
   "chargers_in_warning_state": 1,
   "chargers_in_critical_state": 1,
   "chargers_recovering": 0,
   "total_active_faults": 3,
   "total_faults": 25,
   "total_recovery_attempts": 18,
   "successful_recoveries": 12,
   "failed_recoveries": 4,
   "overall_recovery_success_rate": 66.67,
   "average_charger_health_score": 81.5,
   "total_energy_delivered": 1532.42,
   "system_uptime_percentage": 97.4,
   "uptime_reliable": true
}
```

## Simulator Architecture

The simulator is a managed background task engine (not an uncontrolled request loop):
- `app/services/telemetry_simulator.py`
- Starts/stops via `/api/v1/simulator/start` and `/api/v1/simulator/stop`
- Uses periodic asynchronous cycles to generate telemetry per charger
- Persists generated readings through telemetry service
- Tracks run status, generated reading count, last simulation time

### Electrical assumptions used for simulation

- AC charger types: three-phase style approximation (`I = P / (sqrt(3) * V)`)
- DC charger types: direct output approximation (`I = P / V`)

These are simulation approximations for monitoring behavior, not hardware certification formulas.

## Fault Injection Scenarios

Implemented scenarios (simulation-only, never sent to real hardware):
- `OVERHEATING`
- `LOW_VOLTAGE`
- `OVERCURRENT`
- `COMMUNICATION_FAILURE`
- `POWER_FLUCTUATION`

APIs:
- `POST /api/v1/simulator/inject-fault`
- `POST /api/v1/simulator/clear-fault`
- `GET /api/v1/simulator/injected-faults`

Fault injection is in-memory simulation state and does **not** alter historical telemetry rows.

## Telemetry and Simulator Endpoints

- `POST /api/v1/telemetry`
- `GET /api/v1/telemetry/charger/{charger_id}`
- `GET /api/v1/telemetry/charger/{charger_id}/latest`
- `GET /api/v1/telemetry/charger/{charger_id}/statistics`
- `GET /api/v1/telemetry/charger/{charger_id}/history`
- `POST /api/v1/simulator/start`
- `POST /api/v1/simulator/stop`
- `GET /api/v1/simulator/status`
- `POST /api/v1/simulator/inject-fault`
- `POST /api/v1/simulator/clear-fault`
- `GET /api/v1/simulator/injected-faults`

### Example: start simulator

```json
{
   "interval_seconds": 5,
   "charger_ids": [1, 2, 3]
}
```

### Example: inject fault

```json
{
   "charger_id": 1,
   "fault_type": "OVERHEATING",
   "duration_seconds": 120,
   "severity": "HIGH"
}
```

## Simulation and Monitoring Configuration

Main configurable values (in `.env`, with defaults in settings):
- `TELEMETRY_TEMP_MIN_C`, `TELEMETRY_TEMP_MAX_C`
- `SIMULATION_DEFAULT_INTERVAL_SECONDS`
- `SIMULATION_MIN_INTERVAL_SECONDS`, `SIMULATION_MAX_INTERVAL_SECONDS`
- `SIMULATION_RANDOM_SEED`
- `HEALTH_TEMP_WARNING_C`, `HEALTH_TEMP_CRITICAL_C`
- `HEALTH_VOLTAGE_NOMINAL`
- `HEALTH_VOLTAGE_WARNING_DEVIATION`, `HEALTH_VOLTAGE_CRITICAL_DEVIATION`
- `HEALTH_HEARTBEAT_TIMEOUT_SECONDS`
- `HEALTH_POWER_WARNING_FLUCTUATION_PERCENT`, `HEALTH_POWER_CRITICAL_FLUCTUATION_PERCENT`

## Testing Instructions

Run all tests:

```bash
pytest -q
```

Run telemetry/simulator tests only:

```bash
pytest -q tests/test_telemetry_simulator_api.py
```

Run AI engine tests only:

```bash
pytest -q tests/test_ai_engine.py
```

Run recovery engine tests only:

```bash
pytest -q tests/test_recovery_engine.py
```

Run analytics tests only:

```bash
pytest -q tests/test_analytics_api.py
```

Run charger API tests only:

```bash
pytest -q tests/test_charger_api.py
```

## Database Architecture

This backend uses:
- FastAPI for API endpoints
- SQLAlchemy 2.0 ORM for data access
- PostgreSQL (Neon) as the primary database
- Alembic for schema migrations

### Core Entities

1. `chargers`
   - Stores charger identity, location, hardware profile, current status, and health signals.
2. `telemetry`
   - Time-series operational readings (voltage/current/power/temperature/frequency/energy).
3. `faults`
   - Fault events detected per charger with severity and lifecycle status.
4. `recovery_actions`
   - Automated or manual recovery attempts linked to charger and fault.
5. `predictions`
   - AI inference outputs for failure probability and risk classification.
6. `charger_status_history`
   - Status transition timeline used for reliable uptime/downtime analytics.

### Relationship Map

- One `charger` -> many `telemetry` records
- One `charger` -> many `faults`
- One `charger` -> many `recovery_actions`
- One `charger` -> many `predictions`
- One `charger` -> many `charger_status_history` transitions
- One `fault` -> many `recovery_actions`

## Environment Configuration

Create/update `backend/.env` with at least:

```env
SECRET_KEY=your_secure_secret_key_here
DATABASE_URL=postgresql+psycopg://<user>:<password>@<host>/<db>?sslmode=require
```

Notes:
- Do not hardcode credentials in source code.
- Neon connections should use SSL (`sslmode=require`).
- Connection URL is never printed by the application logs.

## Alembic Migration Commands

Run from `backend/`:

```bash
alembic revision --autogenerate -m "describe_change"
alembic upgrade head
alembic current
alembic history
```

## Database Testing Commands

Run from `backend/`:

```bash
pytest -q
```

Optional focused run:

```bash
pytest -q tests/test_database.py
pytest -q tests/test_charger_api.py
```

## API Health Check

Database health endpoint:

- `GET /api/v1/health/database`

Response shape:

```json
{
  "database_status": "available",
  "connection_status": "connected",
  "timestamp": "2026-12-18T00:00:00+00:00"
}
```

No credentials or connection strings are exposed in this response.

## Verify Tables in Neon

After `alembic upgrade head`, verify with any SQL client connected to Neon:

```sql
SELECT table_name
FROM information_schema.tables
WHERE table_schema = 'public'
   AND table_name IN ('chargers', 'telemetry', 'faults', 'recovery_actions', 'predictions', 'alerts', 'notifications')
ORDER BY table_name;
```

You can also inspect per-table columns:

```sql
SELECT column_name, data_type
FROM information_schema.columns
WHERE table_name = 'chargers'
ORDER BY ordinal_position;
```

## Alert Management & Notification System (Prompt 08)

The backend now includes centralized alerting and in-app notification persistence.

### Architecture

Core modules:

- `app/models/alert.py`
   - Alert records, category/severity/status enums, lifecycle timestamps, metadata.
- `app/models/notification.py`
   - In-app notifications linked to alerts.
- `app/services/alert_service.py`
   - Alert creation, deduplication, acknowledgement/resolution, summary, auto-resolution hooks.
- `app/services/notification_service.py`
   - Notification listing/read/read-all/unread-count and history.
- `app/services/realtime_event_service.py`
   - Optional WebSocket broadcasts for alert/notification updates.
- `app/api/v1/alerts.py`
   - Alert REST endpoints + `/api/v1/alerts/ws` WebSocket endpoint.
- `app/api/v1/notifications.py`
   - Notification REST endpoints.

### Supported alert categories

- `CHARGER_OFFLINE`
- `CHARGER_OVERHEATING`
- `LOW_VOLTAGE`
- `OVERCURRENT`
- `COMMUNICATION_FAILURE`
- `POWER_FLUCTUATION`
- `CRITICAL_FAULT`
- `RECOVERY_FAILED`
- `RECOVERY_SUCCESS`
- `SYSTEM_WARNING`

### Severity levels

- `INFO`
- `WARNING`
- `CRITICAL`

### Alert lifecycle

Statuses:

- `ACTIVE`
- `ACKNOWLEDGED`
- `RESOLVED`

Behavior:

- `POST /alerts/{id}/acknowledge` updates status to `ACKNOWLEDGED` and sets `acknowledged_at` (idempotent).
- `POST /alerts/{id}/resolve` updates status to `RESOLVED` and sets `resolved_at` (idempotent).
- `created_at` is preserved across lifecycle transitions.
- Auto-resolution is applied only when underlying condition is actually cleared (for example status returns `ONLINE` or fault gets resolved).

### Automatic alert generation

Alerts are generated from existing workflows without blocking main operations:

- Charger health state transitions (`OFFLINE`, `WARNING`, `FAULTY`, `ONLINE`) from `ChargerHealthService`.
- AI-detected persisted faults from `AIFaultDetectionService`.
- Recovery outcomes from `RecoveryExecutionService` after telemetry-based verification.

Recovery-specific safeguards:

- `RECOVERY_SUCCESS` is created only after successful verification (`verification_result=True`).
- `RECOVERY_FAILED` is created only on genuine failed verification/failed action path.
- Recovery-start events alone do not mark alerts resolved.

### Deduplication logic

- Active dedup checks use a deterministic `dedup_key`.
- If a matching unresolved (`ACTIVE` / `ACKNOWLEDGED`) alert exists, creation is skipped.
- Duplicate prevention is logged as a structured message.
- Once an alert is `RESOLVED`, the same condition can create a new alert when it reoccurs.

### Notification architecture

- Every newly created alert creates one database-backed notification.
- Notifications support read/unread states, per-item read timestamps, unread counts, and history retrieval.
- Current phase supports in-app notifications only (no paid external providers).

### Alert endpoints

- `GET /api/v1/alerts`
- `GET /api/v1/alerts/{alert_id}`
- `GET /api/v1/alerts/summary`
- `POST /api/v1/alerts/{alert_id}/acknowledge`
- `POST /api/v1/alerts/{alert_id}/resolve`
- `GET /api/v1/alerts/charger/{charger_id}/history`

Supported `GET /api/v1/alerts` filters:

- `charger_id`
- `severity`
- `category`
- `status`
- `page`, `page_size`

### Notification endpoints

- `GET /api/v1/notifications`
- `GET /api/v1/notifications/unread-count`
- `POST /api/v1/notifications/{notification_id}/read`
- `POST /api/v1/notifications/read-all`
- `GET /api/v1/notifications/history`

Supported `GET /api/v1/notifications` filters:

- `is_read`
- `page`, `page_size`

### WebSocket endpoint (optional realtime)

- `GET WS /api/v1/alerts/ws`

Broadcasted event types include:

- `alert_created`
- `alert_acknowledged`
- `alert_resolved`
- `notification_created`
- `notification_read`
- `notifications_read_all`

Persistence is independent of WebSocket clients; alerts/notifications are still stored when no clients are connected.

### Swagger testing steps (alerts + notifications)

1. Open `http://127.0.0.1:8000/docs`.
2. Create charger with `POST /api/v1/chargers`.
3. Trigger fault telemetry using `POST /api/v1/telemetry` (for example high temperature).
4. Open `GET /api/v1/alerts` and verify generated fault/health alerts.
5. Test `POST /api/v1/alerts/{alert_id}/acknowledge`.
6. Test `POST /api/v1/alerts/{alert_id}/resolve`.
7. Check `GET /api/v1/alerts/summary`.
8. Check `GET /api/v1/notifications` and `GET /api/v1/notifications/unread-count`.
9. Mark one notification as read using `POST /api/v1/notifications/{notification_id}/read`.
10. Mark remaining notifications as read with `POST /api/v1/notifications/read-all`.

### Example alert response

```json
{
   "id": 12,
   "charger_id": 4,
   "fault_id": 9,
   "recovery_action_id": null,
   "category": "CHARGER_OVERHEATING",
   "severity": "CRITICAL",
   "title": "Overheating detected",
   "description": "Fault detected for charger 4: Thermal spike detected.",
   "status": "ACTIVE",
   "created_at": "2026-12-19T10:52:11.102000+00:00",
   "updated_at": "2026-12-19T10:52:11.102000+00:00",
   "acknowledged_at": null,
   "resolved_at": null,
   "resolution_details": null,
   "metadata": {
      "fault_type": "OVERHEATING",
      "fault_severity": "CRITICAL"
   }
}
```

### Example notification response

```json
{
   "id": 25,
   "alert_id": 12,
   "charger_id": 4,
   "title": "Overheating detected",
   "message": "Fault detected for charger 4: Thermal spike detected.",
   "severity": "CRITICAL",
   "is_read": false,
   "created_at": "2026-12-19T10:52:11.108000+00:00",
   "read_at": null
}
```
