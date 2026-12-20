---
name: mymane-dashboard-design
description: Design or review MyMane Voice screens, including the browser trial, dashboard tables, call controls and live monitoring in light and dark themes.
---

Apply these defaults to the current [milestone](../../../docs/plan.md). M1 needs only the browser trial controls.

## Theme preferences

- Default to Light even on a dark device. Offer Light, Dark and System. Save the selection per employee, including System as a distinct choice. Only System follows device changes.
- Use neutral surfaces and thin dividers in both themes. Avoid decorative gradients and glows. Verify that switching accounts on the same browser restores each employee's own choice.

## Thin borders and subtle corners

- Use the same corner radii in both themes. Set buttons and inputs to 4px, panels to 6px and dialogs to 8px. Keep shared interior edges square so adjoining panels meet cleanly.
- Use a shared 1 CSS px solid divider for panel edges, table rows and the sidebar. Start with light gray on white and muted slate on dark surfaces. Give adjacent panels one shared edge to avoid a double line.
- Separate related content with spacing and typography. Skip nested outlines and heavy shadows. Use stronger contrast for input edges and a distinct keyboard focus ring outside the control.

## Layout and live calls

- Use Geist, Lucide icons and a collapsible sidebar. Reserve deep indigo for primary actions and selection, emerald for connected or successful states. Pair color with text or an icon.
- Align durations and costs with tabular numerals. Keep the call state, timer and relevant controls visible as the transcript grows. Separate ending a call from muting it.
- Drive waveforms from real audio. Stop them when disconnected and respect reduced motion. Provide a readable status even without animation.
- Check both themes, narrow screens and keyboard navigation. Test long Kannada and Marathi labels, microphone denial, muted audio and reconnection. Confirm focus remains visible and thin dividers stay single at shared edges.
