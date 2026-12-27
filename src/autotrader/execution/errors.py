"""Typed execution outcomes for the Demo order boundary."""


class ExecutionRejected(RuntimeError):
    """The order was definitively not accepted by the venue."""


class OrderNotSubmitted(ExecutionRejected):
    """Local validation or account configuration failed before create_order."""


class DefinitiveDemoOrderRejection(ExecutionRejected):
    """The venue returned a definitive order rejection response."""
