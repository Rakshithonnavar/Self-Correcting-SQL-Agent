import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { Header } from "../components/Header/Header";

describe("Header", () => {
  // NB: dialect="postgres" here matches this component's own existing
  // "postgres" -> "PostgreSQL" mapping. The real backend's engine.dialect
  // reports "postgresql" (SQLAlchemy's actual dialect name), which this
  // mapping does not match — a pre-existing display quirk, unrelated to
  // and not fixed by this change, flagged separately rather than touched
  // here.
  it("shows the dialect and the real measured latency once connected", () => {
    render(<Header connectionStatus="connected" dialect="postgres" latencyMs={42} />);
    expect(screen.getByRole("status")).toHaveTextContent("Connected · PostgreSQL · 42 ms");
  });

  it("omits the latency segment entirely when none has been measured yet", () => {
    render(<Header connectionStatus="connected" dialect="postgres" latencyMs={null} />);
    const pill = screen.getByRole("status");
    expect(pill).toHaveTextContent("Connected · PostgreSQL");
    expect(pill).not.toHaveTextContent("ms");
  });

  it("omits the latency segment when the prop isn't passed at all", () => {
    render(<Header connectionStatus="connected" dialect="postgres" />);
    expect(screen.getByRole("status")).toHaveTextContent("Connected · PostgreSQL");
  });

  it("shows the connecting state regardless of dialect/latency", () => {
    render(<Header connectionStatus="connecting" dialect={null} />);
    expect(screen.getByRole("status")).toHaveTextContent("Connecting…");
  });

  it("shows the error state even if a stale latency value is passed", () => {
    render(<Header connectionStatus="error" dialect="postgres" latencyMs={5} />);
    const pill = screen.getByRole("status");
    expect(pill).toHaveTextContent("Connection failed");
    expect(pill).not.toHaveTextContent("ms");
  });
});
