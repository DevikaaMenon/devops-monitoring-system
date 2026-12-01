# 2. Problem Statement

*Author: Divyanth*

## Motivation

Modern web services are rarely a single program on a single server. They run as several copies (replicas) inside containers, on a cluster that starts, stops and moves them automatically. This brings resilience and easy scaling, but it also makes the system harder to see into. A pod that answered a request a minute ago may no longer exist, the copy answering now may be a different one, and the machine running it may be busy with something else.

In practice, outages are often noticed by users before the team that runs the service. Common examples:

- An online shop's checkout returns errors for 20 minutes after a release. Every server is "up", so the hosting dashboard is green, but half the orders fail.
- A service gets slower and slower because one replica is starved of CPU. Nobody notices until customers complain that pages time out.
- A container keeps crashing and restarting. Kubernetes hides this well (the service stays reachable), so the restarts go unseen until the problem gets worse.

Each of these needs a different kind of signal. The cluster knows whether containers are running and how much CPU and memory they use. Only the application knows whether it is serving users correctly and quickly. A useful monitoring system needs **both**, collected automatically, stored over time and shown on dashboards that someone can read during an incident.

A second problem is **repeatability**. If setting up the cluster, the application and the monitoring takes a page of manual commands, every laptop ends up slightly different, a broken setup takes hours to rebuild, and nobody can say exactly what is deployed.

## Problem

Design and build, on a single laptop, a small but realistic platform that:

1. runs a containerised web application as several replicas on Kubernetes, with health checks and resource limits;
2. exposes **application metrics** (request rate, errors, latency, business events) from the application itself;
3. collects those together with **infrastructure metrics** (node, container and Kubernetes object state) in Prometheus, finding new pods automatically;
4. shows the health of the application and the platform on Grafana dashboards, and raises alerts when something goes wrong;
5. is installed and deployed end to end by Ansible, so it can be rebuilt identically on any team member's laptop with one command;
6. can show, in a live demo, how the system and its monitoring react to failures and to scaling.

## The key question

The project is built around one question: **"If something goes wrong, will we see it, and will we see *what* went wrong?"**

Scenario S4 answers it most clearly (Section 10). When the application starts failing half of its orders, Kubernetes does nothing, because every pod is still alive and ready. Only the application metrics and the error-rate alert show the problem. This is why we built monitoring at both levels instead of relying on the platform's own health checks.
