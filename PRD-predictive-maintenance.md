# PRD: Predictive Maintenance Platform for Motors and VFDs

**Version:** 0.1 (Draft)
**Date:** 2026-05-13
**Status:** Draft — pending stakeholder review
**Author:** TBD
**Product type:** Commercial — sold to industrial customers
**Phase 1 target:** 3 months from project start

---

## Problem Statement

Industrial customers already run preventive maintenance programs for their motors and VFDs, yet unexpected breakdowns still occur — often between scheduled service intervals. Preventive maintenance is calendar-driven, not condition-driven: it either services equipment too early (wasted cost) or too late (fault has already begun). There is no mechanism to continuously monitor actual machine health, detect early degradation signals across multiple parameters simultaneously, or alert engineers before a fault escalates into an unplanned stoppage. The result is that maintenance engineers are always reacting rather than predicting — and plant managers have no data to justify moving from time-based to condition-based maintenance contracts.

---

## Goals

1. **Detect anomalies before failure** — surface a degradation signal at least 24 hours before a predicted fault event, giving operators enough lead time to schedule maintenance during a planned window.
2. **Reduce unplanned downtime** — target a 40–60% reduction in unplanned stoppages within 6 months of full deployment at a site.
3. **Replace time-based with condition-based maintenance** — shift at least 70% of maintenance events from calendar-scheduled to condition-triggered within 12 months.
4. **Give operators a single pane of glass** — all connected motors and VFDs visible in one dashboard with live status, health scores, and alert history; no need to visit each machine or PLC panel.
5. **Enable fast response to alerts** — notifications delivered via Email, MS Teams, and LINE within 5–60 seconds of fault detection; acknowledge and escalate workflows reduce mean time to respond (MTTR).

---

## Non-Goals

**v1 explicitly will NOT include:**

1. **Vibration analysis** — requires dedicated accelerometer hardware not in scope for v1; the system will not attempt bearing fault detection via vibration signature. *(Revisit in v2 once sensor hardware is standardized.)*
2. **Automated work order creation** — the system will raise alerts and log events, but will not integrate with CMMS or ERP systems to auto-generate work orders. *(CMMS integration is a v2 initiative requiring per-customer connector work.)*
3. **Root cause analysis (RCA) engine** — the system will detect and classify anomalies but will not provide a guided RCA workflow explaining *why* a fault occurred. *(Requires labelled fault history that doesn't exist at v1 launch.)*
4. **Multi-tenant SaaS with per-customer billing** — v1 is a single-tenant deployment per customer site; billing and subscription management are handled outside the platform. The system is a commercial product sold and deployed per customer, not a shared-infrastructure SaaS. *(Architecture must be designed to support multi-tenancy in v2 — see P2-03.)*
5. **Mobile native app (iOS/Android)** — v1 delivers a responsive web dashboard. Native app push notifications are out of scope; LINE and MS Teams notifications cover mobile reach. *(Native app is a future consideration based on user adoption data.)*

---

## User Personas

### Persona 1 — Maintenance Engineer (Primary)
Responsible for diagnosing, scheduling, and executing maintenance work across the plant. Technically skilled with good familiarity of motor and VFD behaviour. Currently follows a fixed PM schedule supplemented by reactive callouts when something breaks unexpectedly. Needs early warning signals, trend data, and parameter history to plan condition-based interventions before failures happen.

### Persona 2 — Plant Manager (Primary)
Responsible for production uptime, maintenance budget, and overall plant performance. Reviews KPIs weekly; needs a high-level view of machine health and alert trends to make decisions about maintenance investment, equipment replacement, and contractor scheduling. Key pain point: justifying maintenance spend without data.

### Persona 3 — Plant Operator (Secondary)
Runs the production line on a shift basis. First responder when a fault alert fires. Not deeply technical; needs a clear, unambiguous signal (healthy / at risk / fault) and an actionable notification — not raw sensor data. Currently identifies problems visually or from PLC alarms after the fact.

---

## User Stories

### Maintenance Engineer (Primary)

- As a maintenance engineer, I want to receive an early warning notification when a machine's health score begins declining — before it reaches a critical threshold — so that I can plan a maintenance window instead of responding to an emergency callout.
- As a maintenance engineer, I want to view the historical trend of any parameter for any machine over the past 7, 30, or 90 days so that I can assess the rate of degradation and estimate urgency.
- As a maintenance engineer, I want to see the anomaly score history alongside raw parameter values so that I can understand what triggered an alert and decide whether it warrants immediate action or scheduled maintenance.
- As a maintenance engineer, I want to compare the current operating parameters of a machine against its established healthy baseline so that I can quantify how far it has drifted and present evidence to the plant manager.
- As a maintenance engineer, I want to log a maintenance event (date, type, findings, action taken) against a machine so that the system resets the health baseline and I can track whether the intervention resolved the issue.
- As a maintenance engineer, I want to receive a shift-start email summarising all open and escalating alerts so that I can prioritise my work for the day without having to check the dashboard first.
- As a maintenance engineer, I want to see which parameters are trending in the wrong direction (even if still within safe limits) so that I can schedule a proactive inspection before the next scheduled PM interval.

### Plant Manager (Primary)

- As a plant manager, I want to see a site-level summary of total machines monitored, current alert count, and average fleet health score so that I can assess overall plant health in under one minute during my morning review.
- As a plant manager, I want to view a monthly breakdown of unplanned vs. planned maintenance events per machine so that I can identify repeat offenders and build a business case for equipment replacement or upgrade.
- As a plant manager, I want to see how many unplanned stoppages occurred this month compared to the same period before the system was deployed so that I can demonstrate ROI to leadership.
- As a plant manager, I want to export a health and alert history report for a selected machine and time period as a PDF or CSV so that I can include it in vendor reviews and maintenance audits.

### Plant Operator (Secondary)

- As a plant operator, I want to see all motors and VFDs on a single dashboard with a simple health indicator (healthy / warning / critical / offline) so that I can identify at-risk machines at a glance without walking the floor.
- As a plant operator, I want to receive an alert via LINE within 60 seconds when a machine enters a critical state so that I can take immediate action or contact the maintenance engineer on duty.
- As a plant operator, I want to acknowledge an active alert and add a short note so that my team knows the issue is being handled and we avoid duplicate responses.
- As a plant operator, I want to see which machines are offline or not sending data so that I can investigate connectivity issues before they are mistaken for faults.

---

## Requirements

### Must-Have — P0 (Cannot ship without these)

#### Data Collection & Edge
- **P0-01** Edge service polls each Allen-Bradley PLC via Ethernet/IP using `pycomm3` on a configurable interval (1–30 seconds). PLC is the single data source — motor and VFD data (PowerFlex) is read as PLC tags, not via direct drive connection. Fallback to OPC-UA or Modbus TCP on primary connection failure. Tag-to-parameter mapping is defined per customer in a YAML configuration file.
  - *AC: Edge service recovers automatically within 60 seconds of a PLC reconnection without manual restart.*
  - *AC: Adding or changing a tag mapping requires only a config file edit and service restart — no code change.*
- **P0-02** Edge buffers up to 24 hours of data in local SQLite when the cloud connection is unavailable and replays the buffer on reconnect without data loss or duplication.
  - *AC: On cloud reconnect, all buffered records are delivered in chronological order; InfluxDB write confirms receipt.*
- **P0-03** Edge publishes data to cloud MQTT broker over TLS (port 8883). Each message contains: device ID, timestamp (UTC), parameter name, value, and unit.
  - *AC: Message round-trip from edge collection to InfluxDB write completes within 10 seconds under normal conditions.*

#### Parameters Collected (per device, per poll)
- **P0-04** System collects the following parameters: Current (A), Voltage (V), Motor Temperature (°C), Speed (RPM), Power (kW), Torque (Nm), Output Frequency (Hz), Fault Code, Room/Ambient Temperature (°C), Set Point (RPM or Hz).
  - *AC: All 10 parameters visible in dashboard within 60 seconds of edge service startup.*

#### Storage & Ingestion
- **P0-05** Time-series data is stored in InfluxDB. Relational metadata (devices, sites, users, alerts, maintenance logs) is stored in PostgreSQL.
  - *AC: InfluxDB retains raw data for 90 days; downsampled 1-minute aggregates retained for 2 years.*
- **P0-06** Ingestion service validates incoming data (range checks, type checks, duplicate detection) before writing. Invalid records are logged and quarantined, not silently dropped.

#### Health Score & Anomaly Detection
- **P0-07** System computes a health score (0–100) per device every polling cycle based on deviation of current parameters from the device's learned baseline. Score of 100 = healthy; below 60 = warning; below 40 = critical.
  - *AC: Health score updates within 30 seconds of new data arriving.*
- **P0-08** Isolation Forest model runs on a configurable feature set per device. Model is retrained automatically on a weekly schedule using the most recent 30 days of data.
  - *AC: Model training completes without impacting live data ingestion; model versioned and rollbackable.*
- **P0-09** Linear regression trend detection flags parameters with a statistically significant upward or downward trend over a configurable rolling window (default: 7 days).

#### Alerting & Notifications
- **P0-10** Alert is generated when: (a) health score drops below a configurable threshold, OR (b) any single parameter exceeds its high/low limit, OR (c) anomaly score exceeds a configurable percentile cutoff.
- **P0-11** Notification is delivered within 60 seconds of alert generation via at least one of: Email (SMTP), MS Teams (webhook), LINE Notify API.
  - *AC: Notification contains: machine name, site, alert type, current value, threshold, timestamp, and a link to the dashboard.*
- **P0-12** Alert suppression: if the same alert condition persists, a repeat notification is not sent more than once per configurable cooldown period (default: 30 minutes).

#### Dashboard
- **P0-13** Site overview page: all devices listed with current health score, status indicator (Online / Warning / Critical / Offline), and time since last data received.
- **P0-14** Device detail page: live parameter values, health score gauge, 24-hour trend charts for all 10 parameters.
- **P0-15** Alert list: all active and resolved alerts with timestamp, type, value at trigger, and acknowledgement status.
- **P0-16** User authentication: username/password login; role-based access (Operator, Engineer, Manager, Admin).

#### Infrastructure
- **P0-17** All services deployable via a single `docker compose up` on Ubuntu 22.04 VM. Nginx reverse proxy with SSL termination serves the frontend and API. Each customer gets a fully isolated deployment on their own VM — no shared database, no shared broker.
  - *AC: A fresh customer deployment can be provisioned from a clean Ubuntu VM in under 30 minutes using the provided setup script.*
- **P0-18** Environment configured via `.env` files; no secrets hardcoded in source code. Customer-specific configuration (PLC IP, tag mappings, notification recipients, thresholds) lives in a `config/` directory mounted into containers.
- **P0-19** Edge gateway runs as a separate Docker Compose stack on a dedicated on-premise Linux device (e.g., industrial PC or Raspberry Pi 4). It communicates only outbound to the cloud MQTT broker over port 8883 — no inbound ports required on the plant network.

---

### Nice-to-Have — P1 (Ship soon after v1)

- **P1-01** **Maintenance log** — engineers can record a maintenance event (date, type, description, parts replaced) per device; health score baseline resets after a logged maintenance event.
- **P1-02** **Derived parameter display** — dashboard shows computed values: Power Factor, Motor Load %, Delta T (motor temp − ambient), Set Point Deviation.
- **P1-03** **Shift report email** — configurable daily digest sent to maintenance engineers summarizing: active alerts, machines with declining trends, and top 3 lowest health scores.
- **P1-04** **Historical comparison** — engineer can overlay two time periods on the same chart (e.g., "last week vs. this week") to visualize degradation.
- **P1-05** **Alert escalation** — if an alert is not acknowledged within a configurable time (default: 15 minutes), escalate to a secondary notification recipient.
- **P1-06** **Device configuration UI** — admin can configure thresholds, polling interval, and notification recipients per device from the dashboard (currently requires DB edit or config file).
- **P1-07** **Edge health indicator** — dashboard and device setup wizard display a live edge status indicator (Online / Stale / Offline) for each site, derived from the edge's 30-second MQTT heartbeat. An edge that has not sent a heartbeat within 90 seconds is marked Stale. The wizard's PLC Connection step shows this indicator and disables the connection test when the edge is offline.
  - *AC: Status updates within 35 seconds of an edge going offline.*
  - *AC: Wizard Step 3 remains usable (device can still be created) even when the edge is offline, but a warning is shown and the test button is disabled.*
- **P1-08** **PLC connection test** — on the device setup wizard's PLC Connection step, operators can test whether the edge can reach a saved PLC connection via ICMP ping and TCP port check. The test runs at the edge (the only host on the plant network) and returns results to the browser via MQTT request-reply + HTTP polling. Result shows ping status, port status, and round-trip latency.
  - *AC: Test result appears within 10 seconds of button press under normal network conditions.*
  - *AC: If the edge is offline, the test button is disabled with a clear explanation.*
  - *Prerequisite: P1-07 (edge health) must be implemented first.*
- **P1-09** **Offline edge alert** — if an edge node stops sending data for more than a configurable period, generate an "Edge Offline" alert with notification.
- **P1-10** **PDF/CSV export** — export parameter trend data or alert history for a selected device and date range.

---

### Future Considerations — P2 (Design with these in mind, don't build yet)

- **P2-01** **CMMS integration** — push alerts and maintenance events to external CMMS (SAP PM, Maximo, etc.) via webhook or API connector.
- **P2-02** **Vibration analysis** — integrate accelerometer data for bearing and imbalance fault detection; requires hardware procurement.
- **P2-03** **Multi-tenant SaaS** — isolated data per customer organization; billing, subscription management, and white-label dashboard.
- **P2-04** **Supervised fault classification** — once 6–12 months of labelled fault data exists, train a classifier to identify specific fault types (overload, bearing, insulation degradation).
- **P2-05** **Remaining Useful Life (RUL) estimation** — regression model to estimate days until predicted failure; requires sufficient fault history data.
- **P2-06** **Mobile native app** — iOS/Android app with push notifications and offline-capable device detail view.
- **P2-07** **Energy efficiency module** — track kWh per production unit; alert when energy consumption per cycle increases (early indicator of mechanical inefficiency).
- **P2-08** **PLC tag browser** — from the device setup PLC step, engineers can browse all discoverable tags from the connected PLC (Modbus holding register scan, EtherNet/IP CIP tag enumeration, OPC-UA node tree). Tags can be selected to auto-populate `plc_tag_path` fields. Requires the edge to run a full tag-scan driver per protocol. *Prerequisite: P1-07 (edge online) and a green P1-08 connection test result before scan is initiated.*

---

## Success Metrics

### Leading Indicators (measurable within 30 days of deployment)

| Metric | Target | Measurement |
|--------|--------|-------------|
| Data ingestion uptime | ≥ 99% of expected polling cycles received | InfluxDB write count vs. expected count |
| Alert delivery latency | ≥ 95% of alerts delivered within 60 seconds | Timestamp: alert created vs. notification sent |
| Dashboard daily active users | ≥ 80% of registered operators log in daily | PostgreSQL session log |
| Alert acknowledgement rate | ≥ 90% of alerts acknowledged within 2 hours | Alert table: acknowledged_at field |
| False positive rate | < 20% of alerts are dismissed as non-actionable | Engineer-tagged dismissals in alert log |

### Lagging Indicators (measurable at 3–6 months)

| Metric | Target | Measurement |
|--------|--------|-------------|
| Unplanned downtime events | 40% reduction vs. 3-month pre-deployment baseline | Maintenance log: unplanned event count |
| Mean Time to Detect (MTTD) | Alert generated before failure in ≥ 70% of fault events | Alert timestamp vs. fault timestamp in maintenance log |
| Mean Time to Respond (MTTR) | ≥ 30% reduction vs. baseline | Maintenance log: fault reported → resolved timestamps |
| Planned vs. unplanned maintenance ratio | Shift from ≤30% planned to ≥70% planned | Maintenance log: event type field |
| Health score accuracy | Devices that reach critical score (< 40) have a documented fault within 7 days in ≥ 60% of cases | Correlation of health score history with maintenance log |

---

## Open Questions

| # | Question | Owner | Blocking? |
|---|----------|-------|-----------|
| OQ-01 | What is the nameplate rated current for each motor? Required to compute Motor Load % accurately. | Site / Maintenance Eng | Yes — needed before baseline config |
| OQ-02 | Are fault codes standardized across all VFD brands in scope, or do we need per-brand fault code mapping tables? | Engineering | Yes — affects ingestion schema design |
| OQ-03 | What is the acceptable false positive rate for alerts? Operators become desensitized if too many false alarms are generated, especially during cold-start (first 4 weeks). | Stakeholder | Yes — sets Isolation Forest contamination param |
| OQ-04 | Who owns the notification recipient list per site? How are changes to on-call rosters propagated to the system? | Operations / Plant Manager | No — but needed before go-live |
| OQ-05 | Is there an IT/network security policy governing outbound MQTT connections from the plant network to the cloud? VPN required? | IT / Plant Network Team | Yes — blocks edge deployment |
| OQ-06 | What is the data retention policy? InfluxDB raw data is proposed at 90 days — is this compliant with any local regulations or customer audit requirements? | Legal / Compliance | No — can adjust post-launch |
| OQ-07 | Will the system need to support multiple languages (Thai, English) in the dashboard UI? | Product / Stakeholder | No — can add i18n post-launch |
| OQ-08 | Is MongoDB needed in v1, or can unstructured data (e.g., maintenance notes, raw fault logs) be stored in PostgreSQL JSONB columns? | Engineering | No — affects infra complexity |
| OQ-09 | ~~For the commercial model: will each customer get their own Docker Compose deployment on their own VM, or is there a shared cloud instance with logical data isolation?~~ **RESOLVED: Per-customer isolated deployment — each customer gets their own VM + Docker Compose stack. No shared infra in v1.** | — | Closed |
| OQ-10 | ~~What VFD brands are in scope for the first customer pilot?~~ **RESOLVED: PowerFlex (Allen-Bradley / Rockwell). Data is read from the PLC via Ethernet/IP — not from the drive directly. Edge collector reads PLC tags using `pycomm3`. Tag mapping is configured per customer deployment.** | — | Closed |

---

## Timeline Considerations

### 3-Month Target — Aggressive but Achievable

The 3-month target covers Phase 1 and Phase 2 only. Phase 3 polish and Phase 4 validation follow after the initial go-live.

**Month 1 — Data Pipeline & Foundation (Weeks 1–4)**
Edge collector → MQTT → InfluxDB → PostgreSQL device registry → raw parameter dashboard (read-only). Rule-based threshold alerts via Email and MS Teams. Goal: data flowing end-to-end with at least one live device, alerts functional.

**Month 2 — Intelligence Layer (Weeks 5–8)**
Baseline collection period (2–4 weeks of normal operation data) → Isolation Forest model trained → health score computed and displayed → anomaly alerts added alongside threshold alerts → LINE notifications. Trend regression for key parameters.

**Month 3 — Dashboard & Hardening (Weeks 9–12)**
Full dashboard: device list, health score gauges, trend charts, alert history, alert acknowledgement. Role-based access. Maintenance log (P1-01). Docker Compose production hardening. First customer pilot deployment.

### Hard Dependencies
- Edge network access and firewall rules must be resolved in Week 1 (OQ-05).
- Nameplate motor data (rated current, rated speed) must be collected before health scoring is meaningful (OQ-01).
- At least 2 weeks of clean "normal operation" data is required before the first Isolation Forest model can be trained — this means ML cannot be live until approximately Week 6–7 at earliest.
- **Note on 3-month timeline:** The Isolation Forest cold-start period (2–4 weeks of data collection) compresses Month 2. P1 features should be treated as stretch goals within the 3-month window unless the team has sufficient capacity.

### Hard Dependencies
- Edge network access and firewall rules must be resolved before any edge deployment (OQ-05).
- Nameplate motor data must be collected before health scoring is meaningful (OQ-01).
- At least 2 weeks of clean "normal operation" data is required before the first Isolation Forest model can be trained.

---

## Appendix: Monitored Parameters Reference

| Parameter | Unit | Source | Primary Use |
|-----------|------|--------|-------------|
| Current | A | VFD / PLC | Overload detection, load trending |
| Voltage | V | VFD / PLC | Voltage imbalance detection |
| Motor Temperature | °C | Sensor / PLC | Winding health, thermal protection |
| Speed | RPM | VFD | Speed deviation from set point |
| Power | kW | VFD / PLC | Load efficiency trending |
| Torque | Nm | VFD | Mechanical load anomaly |
| Output Frequency | Hz | VFD | VFD control loop health |
| Fault Code | — | VFD / PLC | Direct fault classification |
| Room / Ambient Temp | °C | Sensor | Delta T computation, seasonal normalization |
| Set Point | RPM or Hz | PLC | Set point deviation detection |
| Motor Load % *(derived)* | % | Computed | Overload trending, capacity planning |
| Power Factor *(derived)* | — | Computed | Load quality, capacitor bank health |
| Delta T *(derived)* | °C | Computed | Thermal anomaly, normalized for ambient |
| Set Point Deviation *(derived)* | % | Computed | VFD control loop degradation signal |

---

*This document is a living spec. All open questions should be resolved before Phase 1 development begins. Sections marked TBD should be completed by the product owner before the spec is considered approved.*
