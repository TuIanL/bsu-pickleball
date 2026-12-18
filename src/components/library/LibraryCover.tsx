import { useState } from "react";
import { Video } from "lucide-react";
import type { CoverLayoutInput } from "./libraryCoverLayout";
import { coverLayout } from "./libraryCoverLayout";
import { isDualLibraryKind } from "../../services/libraryAdapter";

function CoverPlaceholder({ lane, className = "" }: { lane: string; className?: string }) {
  return (
    <div
      className={`relative grid place-items-center overflow-hidden bg-gradient-to-br from-[var(--ui-surface-subtle)] to-[var(--ui-border-soft)] ${className}`}
      data-cover-placeholder={lane}
    >
      <svg
        className="pointer-events-none absolute inset-0 h-full w-full opacity-15"
        viewBox="0 0 100 60"
        preserveAspectRatio="xMidYMid slice"
        aria-hidden="true"
      >
        <rect x="4" y="3" width="92" height="54" fill="none" stroke="#475569" strokeWidth="0.6" />
        <line x1="4" y1="30" x2="96" y2="30" stroke="#475569" strokeWidth="0.6" />
        <line x1="4" y1="20" x2="96" y2="20" stroke="#475569" strokeWidth="0.6" strokeDasharray="2 1.6" />
        <line x1="4" y1="40" x2="96" y2="40" stroke="#475569" strokeWidth="0.6" strokeDasharray="2 1.6" />
        <line x1="50" y1="3" x2="50" y2="57" stroke="#475569" strokeWidth="0.6" />
      </svg>
      <Video size={36} aria-hidden="true" className="relative text-[var(--capture-text-muted,#8f9d96)]/60" />
    </div>
  );
}

function PosterImage({ src, alt, lane, className }: { src?: string; alt: string; lane: string; className: string }) {
  const [failedUrl, setFailedUrl] = useState<string>();
  if (!src || failedUrl === src) return <CoverPlaceholder lane={lane} className={className} />;
  return (
    <img
      src={src}
      alt={alt}
      loading="lazy"
      className={`block h-full object-cover ${className}`}
      onError={() => setFailedUrl(src)}
    />
  );
}

interface LibraryCoverProps {
  item: CoverLayoutInput;
  alt?: string;
}

/** 比赛库封面只显示 poster 图片或中性占位，不读取视频流。 */
export function LibraryCover({ item, alt = "比赛封面" }: LibraryCoverProps) {
  const layout = coverLayout(item);
  const showDualBadge = item.cameraSetup === "dual" || isDualLibraryKind(item.sourceType);

  return (
    <div className="relative h-full w-full overflow-hidden">
      {layout.kind === "dual" ? (
        <div className="flex h-full w-full items-stretch">
          <PosterImage
            key={layout.left ?? "cam_1-empty"}
            src={layout.left}
            alt={`${alt} · 机位 1`}
            lane="cam_1"
            className="w-1/2 shrink-0"
          />
          <PosterImage
            key={layout.right ?? "cam_2-empty"}
            src={layout.right}
            alt={`${alt} · 机位 2`}
            lane="cam_2"
            className="w-1/2 shrink-0 border-l border-white/60"
          />
        </div>
      ) : (
        <PosterImage key={layout.src ?? "single-empty"} src={layout.src} alt={alt} lane="single" className="w-full" />
      )}
      {showDualBadge && (
        <span className="absolute right-2 top-2 inline-flex items-center gap-1 rounded-md bg-black/45 px-2 py-0.5 text-[10px] font-bold text-white">
          双摄
        </span>
      )}
    </div>
  );
}
