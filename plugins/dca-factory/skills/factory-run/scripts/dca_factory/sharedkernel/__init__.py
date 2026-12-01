"""The shared kernel — what several bounded contexts share and none owns: the reading of a project's markdown and
its profile, and the one boundary to the platform and the environment (`adapter/outgoing/platform/`).

It depends on no bounded context (DCA-STR-002); the contexts depend on it."""

from ..building_blocks import SharedKernel

__dca__ = SharedKernel()
