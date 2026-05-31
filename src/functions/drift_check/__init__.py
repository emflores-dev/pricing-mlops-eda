from __future__ import annotations

"""Drift check Azure Durable Function.

Entry points:
  - drift_check_http_start  : HTTP trigger → starts a new orchestration
  - drift_check_orchestrator: Durable orchestrator → fans out to activities
  - activity_load_data      : Activity — loads baseline + current data from ADLS
  - activity_run_psi        : Activity — computes PSI for all PSI-monitored features
  - activity_run_ks         : Activity — computes KS for KS-monitored features
  - activity_run_proportion : Activity — runs the proportion z-test
  - activity_write_results  : Activity — writes audit rows and traffic-light decision

DataFrames are NEVER passed between activities. Only blob URIs flow through
the orchestrator — each activity reads its own data from ADLS.
"""
