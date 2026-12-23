<div align="center">
  
# Vanguard Sentinel

![](Vanguard.png)

### Open Source Knowledge-First Data OS for Cybersecurity

*A lightweight, locally-hosted alternative to Palantir Foundry & AIP — built for Cybersecurity Log Analysis and Threat Detection.*

[![License: MIT](https://img.shields.io/badge/License-MIT-cyan.svg)](LICENSE)
[![Python](https://img.shields.io/badge/Python-3.11+-blue.svg)](https://python.org)
[![Next.js](https://img.shields.io/badge/Next.js-15-black.svg)](https://nextjs.org)
[![Neo4j](https://img.shields.io/badge/Neo4j-Community-green.svg)](https://neo4j.com)
[![CI](https://github.com/Dhy4n-117/Vanguard/actions/workflows/ci.yml/badge.svg)](https://github.com/Dhy4n-117/Vanguard/actions)
[![PRs Welcome](https://img.shields.io/badge/PRs-welcome-brightgreen.svg)](CONTRIBUTING.md)
[![Security Policy](https://img.shields.io/badge/Security-Policy-red.svg)](SECURITY.md)

</div>

---

## Overview

Vanguard Sentinel ingests raw server logs, extracts cybersecurity entities (Threat Actors, IPs, Assets, Vulnerabilities), builds a knowledge graph in **Neo4j**, enables semantic search via **ChromaDB**, and exposes a natural-language **GraphRAG** query interface powered by **LangChain + local AI (Ollama)** — all wrapped in a cyberpunk-inspired glassmorphism frontend.

## 🎥 Dashboard in Action
`![Demo](Vanguard_Demo.gif)`


---

## ✨ Features

### Core Platform
- **📊 Interactive Threat Graph** — 2D force-directed visualization with node filtering, detail inspection panel, and PNG export.
- **💬 Agentic Security Actions** — Issue commands to "Isolate" assets or calculate "Blast Radius" via natural language chat.
- **🔥 Attack Playbook Templates** — 5 predefined attack scenarios (APT28, Ransomware, Insider Threat, DDoS, Supply Chain) with multi-stage visual timelines.
- **🧠 Advanced GraphRAG** — Recursive path traversal logic to visualize complex threat chains automatically.
- **🏠 Zero-Trust Local AI** — Runs on `llama3` or `qwen2.5` (for low-RAM machines) via Ollama.

### Visualization & Analytics
- **📈 Analytics Dashboard** — Full-screen analytics view with severity distribution charts, top targeted assets, node type breakdown, attack frequency sparklines, and threat actor activity tables — all built with pure Canvas/SVG.
- **🌐 Network Topology Map** — Zone-based network layout (External → DMZ → Internal → Data Layer) with color-coded bezier connection paths and smart node classification.
- **🌍 Geo-Threat Map** — Interactive Leaflet.js world map with CartoDB dark tiles showing threat actor origins (red), protected assets (blue), and IP addresses (amber) with animated attack-path arcs across the globe.
- **🎯 MITRE ATT&CK Heatmap** — Full-screen coverage matrix mapping 14 ATT&CK tactics × 48 techniques with dynamic color-coded intensity based on live graph data. Auto-maps threat actors, CVEs, and log events to technique IDs.
- **🔍 Semantic Log Search** — Vector-based search modal over raw log text via ChromaDB.
- **⏱️ Threat Timeline** — Chronological horizontal timeline of security events for incident sequencing.
- **🔗 Alert Correlation Engine** — Groups related events into correlated attack chains using source IP windowing, target asset matching, and sequential attack pattern detection (Scan → Exploit → Lateral → Exfil).

### Security Operations
- **🚨 Real-Time Toast Notifications** — Critical/high severity events trigger cyberpunk-styled alert toasts in real-time.
- **📋 Incident Report Generator** — Backend endpoint + one-click frontend download that compiles current graph state into a structured Markdown incident report.
- **🧠 AI Incident Summary** — Auto-generated plain-English incident analysis card with threat actor attribution, attack chain description, and copy-to-clipboard — powered by template-based NLG.
- **🛡️ Threat Intel Panel (OSINT)** — Slide-out intelligence panel with simulated reputation scores, ISP/country attribution, malware family associations, and MITRE TTP mappings for IPs and threat actors.
- **📊 Risk Scoring Engine** — Dynamic 0-100 risk scores per node calculated from degree centrality, threat actor proximity, vulnerability count, and severity weighting.
- **🔴 Live Attack Simulator** — Visual multi-stage attack demonstrations (Port Scan → Brute Force → Exfiltration) with graph diffing support.
- **🔎 Graph Filtering** — Dynamic filter chips to show/hide specific node types (Threat Actors, IPs, Assets, Vulnerabilities, Log Entries).
- **🗂️ Node Detail Panel** — Slide-out glassmorphism sidebar with full node metadata, connection summaries, and expansion actions.

### Developer Experience
- **⌨️ Keyboard Shortcuts** — `Ctrl+K` search, `Ctrl+Shift+A` attack playbooks, `Ctrl+B` toggle chat, `?` to view all shortcuts.
- **🧭 Sidebar Navigation** — Expandable/collapsible icon sidebar with quick access to Dashboard, Analytics, Topology, Playbooks, Report, and Shortcuts.
- **🛡️ Error Boundaries** — React error boundaries per panel, so a crash in one component won't take down the whole dashboard.
- **📱 PWA Support** — Installable web app with manifest.json and theme configuration.
- **🔒 CI/CD Pipeline** — GitHub Actions workflow for frontend lint/build, backend validation, and dependency security audits.

---



## Suricata EVE JSON ingestion (SAGIR Phase 2)

The backend accepts decoded Suricata EVE JSON events through:

- `POST /api/ingest/suricata` — one EVE JSON event.
- `POST /api/ingest/suricata/batch` — between 1 and 50 events per request.

The first adapter supports common EVE event types including `alert`, `flow`,
`dns`, `http`, `tls`, and `ssh`. Events are normalized and stored in Neo4j
(`LogEntry` and observed `IPAddress` nodes) and indexed in ChromaDB with
source/provenance metadata. The destination IP is represented as an observed
destination, not automatically claimed to be a known asset. No threat actor
identity is inferred from an IP address.

Example request:

```json
{
  "timestamp": "2026-12-22T12:00:00.000000+0000",
  "event_type": "alert",
  "src_ip": "192.0.2.10",
  "src_port": 51514,
  "dest_ip": "198.51.100.20",
  "dest_port": 443,
  "proto": "TCP",
  "flow_id": 123456,
  "alert": {
    "signature": "ET SCAN Possible Scan",
    "signature_id": 2024001,
    "category": "Attempted Information Leak",
    "severity": 1
  }
}
```

Send this object as the JSON request body to
`http://localhost:8000/api/ingest/suricata`. The adapter accepts one event up
to 64 KB. For batch requests, use a JSON object with an `events` array. Events
are marked `observed_unverified`; EVE content is untrusted evidence and must
not be treated as trusted instructions by the LLM.

## Architecture

## SAGIR hardening baseline (in progress)

- Demo ingestion no longer clears existing Neo4j or ChromaDB data.
- Generated Cypher is validated as a single read-only MATCH query and executed in a Neo4j read transaction.
- Retrieved log text is labelled as untrusted evidence; prompt-injection-like content is flagged and excluded from LLM context.
- Webhook graph relationships use the declared ontology relationship names.
- ChromaDB uses upsert for retry-safe indexing and stores basic source/trust provenance.

This is a first security and data-integrity pass, not a claim that the complete SAGIR requirements are finished. Authentication/authorization, Suricata ingestion, adaptive retrieval, attack-sequence analytics, response execution, and response verification remain future implementation phases.
