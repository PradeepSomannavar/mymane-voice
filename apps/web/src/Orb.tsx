import { useEffect, useRef } from "react";
export function Orb({ active, level }: { active: boolean; level: number }) {
  const ref = useRef<HTMLCanvasElement>(null);
  const intensity = useRef(level);
  intensity.current = level;
  useEffect(() => {
    const c = ref.current!,
      ctx = c.getContext("2d")!;
    const reduce = matchMedia("(prefers-reduced-motion: reduce)").matches;
    let frame = 0,
      last = 0;
    function draw(ms: number) {
      if (active && !reduce) frame = requestAnimationFrame(draw);
      if (ms && ms - last < 40) return;
      last = ms;
      let t = active && !reduce ? ms / 1150 : 0;
      const power = active ? intensity.current : 0;
      ctx.setTransform(2, 0, 0, 2, 256, 256);
      ctx.clearRect(-128, -128, 256, 256);
      ctx.save();
      ctx.beginPath();
      ctx.arc(0, 0, 112, 0, 2 * Math.PI);
      ctx.clip();
      const base = ctx.createLinearGradient(-50, -100, 50, 100);
      ["#d6e7ff", "#8eabff", "#6961ff", "#4233d7", "#a199ff"].forEach(
        (col, i) => base.addColorStop(i / 4, col),
      );
      ctx.fillStyle = base;
      ctx.fillRect(-115, -115, 230, 230);
      for (let band = 0; band < 4; band++) {
        for (let j = 0; j < 84; j++) {
          let f = j / 83;
          ctx.beginPath();
          for (let x = -113; x <= 114; x += 2) {
            let u = x / 112,
              a = u * 2.6 + t + band * 1.62;
            let y =
              (band - 1.5) * 26 +
              (f - 0.5) * (62 + 24 * Math.cos(a)) +
              (24 + power * 16) * Math.sin(a + f * 0.95) +
              12 * Math.cos(u * 4 - f * 2 - t * 0.7) +
              16 * u * u;
            ctx.lineTo(x, y);
          }
          ctx.lineWidth = 0.75;
          ctx.strokeStyle =
            band === 1
              ? "rgba(224,249,255,.39)"
              : band === 2
                ? "rgba(50,13,196,.23)"
                : "rgba(234,241,255,.34)";
          ctx.stroke();
        }
      }
      const gloss = ctx.createRadialGradient(-10, -8, 63, 0, 0, 114);
      gloss.addColorStop(0, "#ffffff00");
      gloss.addColorStop(0.78, "#baddff42");
      gloss.addColorStop(1, "#f6fdffce");
      ctx.fillStyle = gloss;
      ctx.fillRect(-114, -114, 228, 228);
      ctx.restore();
    }
    draw(0);
    return () => cancelAnimationFrame(frame);
  }, [active]);
  return (
    <canvas aria-hidden ref={ref} width="512" height="512" className="orb" />
  );
}
