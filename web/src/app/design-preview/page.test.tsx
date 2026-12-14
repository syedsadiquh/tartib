import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import DesignPreviewPage from "./page";

/**
 * The preview is WEB-01's acceptance surface: if a token, a type level or a
 * block kind stops rendering, the design system lost something and this test
 * says which one.
 */
describe("design preview", () => {
  it("renders both themes side by side", () => {
    render(<DesignPreviewPage />);

    expect(screen.getByTestId("panel-dark")).toBeInTheDocument();
    expect(screen.getByTestId("panel-light")).toBeInTheDocument();
  });

  it("shows every base and derived token in each theme", () => {
    render(<DesignPreviewPage />);

    // 20 base + 19 derived tokens, twice.
    expect(screen.getAllByTestId("swatch")).toHaveLength(78);
    // Both themes carry the same token names, so each appears twice.
    expect(document.querySelectorAll('[data-token="canvas"]')).toHaveLength(2);
    expect(document.querySelectorAll('[data-token="text-faint"]')).toHaveLength(2);
  });

  it("shows the 10 type levels, the radii and every block kind in each theme", () => {
    render(<DesignPreviewPage />);

    expect(screen.getAllByTestId("type-level")).toHaveLength(20);
    expect(screen.getAllByTestId("radius")).toHaveLength(10);
    // five block kinds plus the pinned block, twice.
    expect(screen.getAllByTestId("block-kind")).toHaveLength(10);
    expect(screen.getAllByTestId("block-kind-pinned")).toHaveLength(2);
    expect(screen.getAllByText("read-only")).toHaveLength(2);
  });

  it("shows the component library in both themes", () => {
    render(<DesignPreviewPage />);

    // sixteen rows of components, once per theme panel.
    expect(screen.getAllByTestId("component-row")).toHaveLength(32);
    // the three form controls appear once per theme.
    expect(screen.getAllByTestId("switch")).toHaveLength(2);
    expect(screen.getAllByTestId("checkbox")).toHaveLength(2);
    expect(screen.getAllByTestId("select-trigger")).toHaveLength(2);
    expect(screen.getAllByTestId("combobox-input")).toHaveLength(2);
    expect(screen.getAllByTestId("number-input")).toHaveLength(2);
    expect(screen.getAllByTestId("time-input")).toHaveLength(2);
    expect(screen.getAllByTestId("date-input")).toHaveLength(2);
    // the interaction primitives, once per theme.
    expect(screen.getAllByTestId("chip")).toHaveLength(10);
    expect(screen.getAllByTestId("segmented-progress")).toHaveLength(2);
    expect(screen.getAllByTestId("streak-dots")).toHaveLength(2);
    expect(screen.getAllByTestId("long-press")).toHaveLength(2);
    // nine tone pills per theme; three counts (two in the Badge row, one as the
    // Section action).
    expect(screen.getAllByTestId("badge")).toHaveLength(18);
    expect(screen.getAllByTestId("badge-count")).toHaveLength(6);
    // the states that are easy to ship broken.
    expect(screen.getAllByTestId("marker-ai")).toHaveLength(2);
    expect(screen.getAllByTestId("marker-auto")).toHaveLength(2);
    expect(screen.getAllByTestId("skeleton")).toHaveLength(2);
    expect(screen.getAllByTestId("empty-state")).toHaveLength(2);
    expect(screen.getAllByTestId("error-state")).toHaveLength(2);
    // the drawer is inline (not portalled), so it appears in both panels; the
    // sheet and the confirm dialog are closed until a trigger is clicked.
    expect(screen.getAllByTestId("drawer")).toHaveLength(2);
  });
});
