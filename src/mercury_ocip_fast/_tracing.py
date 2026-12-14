"""OpenTelemetry span helpers for OCI-P clients."""

from collections.abc import Iterator, Mapping, Sequence
from contextlib import contextmanager

from opentelemetry import trace
from opentelemetry.trace import Span, SpanKind

from mercury_ocip_fast.commands.base_command import OCIRequest, OCIResponse

_tracer = trace.get_tracer("mercury_ocip_fast")

type _AttrValue = str | int | Sequence[str]


@contextmanager
def _ocip_span(
    name: str,
    *,
    host: str,
    port: int | None,
    extra: Mapping[str, _AttrValue] | None = None,
) -> Iterator[Span]:
    """Start a client span with standard BroadWorks OCI-P attributes."""
    attributes: dict[str, _AttrValue] = {
        "peer.service": f"broadworks-ocip:{host}",
        "server.address": host,
    }
    if port is not None:
        attributes["server.port"] = port
    if extra:
        attributes.update(extra)

    with _tracer.start_as_current_span(
        name, kind=SpanKind.CLIENT, attributes=attributes
    ) as span:
        yield span


@contextmanager
def login_span(host: str, port: int | None) -> Iterator[Span]:
    """Start a client span for an OCI-P login."""
    with _ocip_span("ocip.login", host=host, port=port) as span:
        yield span


@contextmanager
def command_span[R: OCIResponse](
    host: str,
    port: int | None,
    request: OCIRequest[R] | Sequence[OCIRequest[R]],
) -> Iterator[Span]:
    """Start a client span for a single OCI-P command or a batch."""
    if isinstance(request, OCIRequest):
        cmd_name = type(request).__name__
        with _ocip_span(
            f"ocip.{cmd_name}",
            host=host,
            port=port,
            extra={"ocip.command": cmd_name},
        ) as span:
            yield span
    else:
        with _ocip_span(
            "ocip.batch",
            host=host,
            port=port,
            extra={
                "ocip.batch_size": len(request),
                "ocip.commands": sorted({type(r).__name__ for r in request}),
            },
        ) as span:
            yield span
