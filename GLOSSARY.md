# DockPilot

A desktop app and terminal CLI for managing local Docker resources (containers, images, volumes, networks, compose projects) on macOS and Linux.

## Language

**Runtime**:
Whatever provides the Docker daemon on this machine: the Colima VM on macOS, the native `dockerd` on Linux. DockPilot talks to a Runtime; only Runtime code discovers, starts, or stops one.
_Avoid_: engine, backend, daemon (when you mean the provider), Colima (when you mean either platform)

### Compose

**Compose project**:
A named group of containers started together from one compose file.
_Avoid_: stack, app, compose group

**Service**:
One named role within a Compose project; its containers are instances of that role.
_Avoid_: compose container, component

**Standalone container**:
A container that belongs to no Compose project.
_Avoid_: loose container, plain container, unmanaged container
