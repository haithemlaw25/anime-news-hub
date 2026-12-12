# Frontend Design Skill

High-craft UI engineering rules for the otaku news hub:

- **Aesthetic:** Layered translucent surfaces (glassmorphism), crisp `1px` inner borders, subtle ambient glow. Avoid generic templates.
- **Bilingual:** Use logical CSS properties (`margin-inline`, `padding-inline`, `inset-inline`) to support seamless Arabic RTL and English LTR mirroring.
- **Performance:** GPU-composited animations (`transform` and `opacity` only) with `cubic-bezier(0.16, 1, 0.3, 1)` curves.
