import { useCallback, useEffect, useRef, useState } from "react";

export const PLAYER_CHROME_IDLE_MS = 3000;

/**
 * 全屏播放时控制栏自动隐藏：静止 3 秒后隐藏，移动鼠标、触摸、按键或聚焦时出现；
 * 鼠标停在控制栏上时不隐藏。autoHide 为 false（暂停或非全屏）时始终显示。
 */
export function usePlayerChrome(autoHide: boolean) {
  const [idle, setIdle] = useState(false);
  const timerRef = useRef<number | undefined>(undefined);
  const overBarRef = useRef(false);

  const wake = useCallback(() => {
    window.clearTimeout(timerRef.current);
    setIdle(false);
    if (!autoHide || overBarRef.current) return;
    timerRef.current = window.setTimeout(() => setIdle(true), PLAYER_CHROME_IDLE_MS);
  }, [autoHide]);

  useEffect(() => {
    if (!autoHide) return;
    timerRef.current = window.setTimeout(() => setIdle(true), PLAYER_CHROME_IDLE_MS);
    return () => {
      window.clearTimeout(timerRef.current);
      setIdle(false);
    };
  }, [autoHide]);

  return {
    chromeVisible: !autoHide || !idle,
    chromeProps: { onPointerMove: wake, onPointerDown: wake, onKeyDown: wake, onFocus: wake },
    chromeBarProps: {
      onPointerEnter: (event: React.PointerEvent) => {
        // 触摸没有“离开”的概念，不能让一次点按把控制栏永久钉住。
        overBarRef.current = event.pointerType === "mouse";
        wake();
      },
      onPointerLeave: () => {
        overBarRef.current = false;
        wake();
      },
    },
  };
}
