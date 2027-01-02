import { act, renderHook } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { PLAYER_CHROME_IDLE_MS, usePlayerChrome } from "./usePlayerChrome";

beforeEach(() => { vi.useFakeTimers(); });
afterEach(() => { vi.useRealTimers(); });
const idle = () => act(() => { vi.advanceTimersByTime(PLAYER_CHROME_IDLE_MS); });

it("hides controls after the pointer rests, and shows them on movement or pause", () => {
  const { result, rerender } = renderHook(({ autoHide }) => usePlayerChrome(autoHide), { initialProps: { autoHide: true } });
  expect(result.current.chromeVisible).toBe(true);
  idle();
  expect(result.current.chromeVisible).toBe(false);
  act(() => result.current.chromeProps.onPointerMove());
  expect(result.current.chromeVisible).toBe(true);
  idle();
  expect(result.current.chromeVisible).toBe(false);
  rerender({ autoHide: false });
  expect(result.current.chromeVisible).toBe(true);
  idle();
  expect(result.current.chromeVisible).toBe(true);
});

it("keeps controls visible while the mouse is over a control bar", () => {
  const { result } = renderHook(() => usePlayerChrome(true));
  act(() => result.current.chromeBarProps.onPointerEnter({ pointerType: "mouse" } as React.PointerEvent));
  idle();
  expect(result.current.chromeVisible).toBe(true);
  act(() => result.current.chromeBarProps.onPointerLeave());
  idle();
  expect(result.current.chromeVisible).toBe(false);
});
