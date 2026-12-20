import type { LibraryItemKind } from "../../services/libraryAdapter";

export interface CoverLayoutInput {
  sourceType: LibraryItemKind;
  cameraSetup?: "single" | "dual";
  thumbnailUrl?: string;
  cameraPosterSources?: { cam_1?: string; cam_2?: string };
}

export type CoverLayout =
  | { kind: "single"; src?: string }
  | { kind: "dual"; left?: string; right?: string };

/** 根据可用 poster 推导单图或预录双摄布局。 */
export function coverLayout(item: CoverLayoutInput): CoverLayout {
  const posters = item.cameraPosterSources;
  if (item.sourceType === "prerecorded" && (posters?.cam_1 || posters?.cam_2)) {
    return { kind: "dual", left: posters.cam_1, right: posters.cam_2 };
  }
  return { kind: "single", src: item.thumbnailUrl };
}
