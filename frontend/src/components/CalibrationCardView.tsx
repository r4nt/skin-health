export function CalibrationCardView() {
  return (
    <section className="card calibration-view">
      <div className="row-between">
        <div>
          <h2>Printable 10×10 mm Calibration Card</h2>
          <p className="muted small">
            Authentic OpenCV <code>DICT_4X4_50</code> ArUco fiducials (10×10 mm) paired with an 18%
            neutral gray white-balance patch and millimeter scale.
          </p>
        </div>
        <div className="btn-group">
          <a
            href="/api/v1/calibration-card.svg"
            target="_blank"
            rel="noreferrer"
            className="btn btn-primary"
          >
            Open True-Scale SVG
          </a>
          <button type="button" className="btn btn-secondary" onClick={() => window.print()}>
            Print Page
          </button>
        </div>
      </div>

      <ol className="print-steps">
        <li>
          Open the <strong>True-Scale SVG</strong> and print on matte white paper or cardstock.
        </li>
        <li>
          Set print scale to <strong>100% / Actual Size</strong> (disable <em>Fit to Page</em> or{" "}
          <em>Shrink to Fit</em>).
        </li>
        <li>
          Verify the bottom verification bar measures <strong>exactly 50.0 mm</strong> with a
          physical ruler before cutting out the pocket cards.
        </li>
        <li>
          Hold a card flat right next to the spot (same focal plane) during close-up shots so
          Milestone 2 OpenCV calibration can compute exact <code>px_per_mm</code> and normalize
          color.
        </li>
      </ol>

      <div className="calibration-preview">
        <img
          src="/api/v1/calibration-card.svg"
          alt="Printable 10x10 mm ArUco and 18% neutral gray calibration cards"
        />
      </div>
    </section>
  );
}
