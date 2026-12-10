import { render } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import type { ShotLanding } from "../../../types/shotLandings";
import { LandingCourtMap, toCourtMapY } from "./LandingCourtMap";

function landing(id: string, x: number, y: number, relation: string): ShotLanding {
  return { landing_id: `l-${id}`, shot_id: id, landing_status: "available", target_x_ft: x, target_y_ft: y, target_relation: relation, court_location: "inside_court" } as unknown as ShotLanding;
}

describe("LandingCourtMap", () => {
  it("keeps target-half landings inside the drawn court", () => {
    const { container } = render(<LandingCourtMap landings={[landing("a", 5, 40, "target_half"), landing("b", 15, 25, "target_half"), landing("c", 10, 10, "own_half")]} onSelect={() => {}} />);
    const [minX, minY, width, height] = container.querySelector("svg")!.getAttribute("viewBox")!.split(" ").map(Number);
    const circles = [...container.querySelectorAll("circle")];
    expect(circles).toHaveLength(3);
    for (const circle of circles) {
      const cy = Number(circle.getAttribute("cy"));
      expect(cy).toBeGreaterThanOrEqual(minY);
      expect(cy).toBeLessThanOrEqual(minY + height);
      expect(Number(circle.getAttribute("cx"))).toBeLessThanOrEqual(minX + width);
    }
  });

  it("puts the target baseline at the top and the net in the middle", () => {
    expect(toCourtMapY(44)).toBe(0);
    expect(toCourtMapY(22)).toBe(22);
    expect(toCourtMapY(0)).toBe(44);
  });
});
