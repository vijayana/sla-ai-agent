#!/bin/bash
cd /Users/vijayan.a/sla-ai-agent
export $(cat .env | xargs)
 /Users/vijayan.a/sla-ai-agent/venv/bin/python /Users/vijayan.a/sla-ai-agent/sla_agent.py >> /Users/vijayan.a/sla-ai-agent/agent.log 2>&1
