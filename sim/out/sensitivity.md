# Sensitivity of the ASU trip scenario

One factor at a time. Reference: H2 network 165.6 m3 (15.6 m3 of piping from layout.json + 150 m3 assumed equipment), N2 network 104.9 m3 (4.9 m3 + 100 m3 assumed), PI gain 3.0, ramp 0.92 %/min.

| Case | flare_open (s) | flare_closed (s) | flare peak (t/h) | H2 flared (t) | H2 returned to burners (t) | max H2 pressure (bar) |
|---|---|---|---|---|---|---|
| Reference | 370 | 1490 | 4.21 | 0.45 | 0.32 | 26.20 |
| Network volumes x0.5 | 350 | 1490 | 4.23 | 0.46 | 0.32 | 26.23 |
| Network volumes x1.5 | 380 | 1490 | 3.85 | 0.44 | 0.32 | 26.21 |
| PI gain x0.5 | 370 | 1490 | 4.26 | 0.45 | 0.32 | 26.49 |
| PI gain x1.5 | 360 | 1490 | 3.95 | 0.44 | 0.32 | 26.14 |
| Operator ramp x0.5 (0.46 %/min) | 370 | 2380 | 4.21 | 0.73 | 0.45 | 26.20 |
| Operator ramp x1.5 (1.38 %/min) | 370 | 1190 | 4.21 | 0.35 | 0.26 | 26.20 |

Conclusion : les volumes des réseaux et les gains des régulateurs changent surtout l'ouverture de la torchère (au plus 20 s d'écart) et la taille du pic, alors que c'est la rampe des opérateurs qui décide du moment où la torchère s'éteint (2380, 1190 s pour une rampe 50 % plus lente puis 50 % plus rapide, contre 1490 s), et la quantité d'hydrogène brûlé suit la même rampe.
