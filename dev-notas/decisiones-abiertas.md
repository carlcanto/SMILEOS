# Decisiones abiertas

Cada punto marcado **[POR CONFIRMAR]** durante el desarrollo: qué falta decidir, quién lo
decide, el valor provisional con el que se siguió y dónde está el detalle. Documento
acumulativo; vive solo en `cc/dev` y nunca llega a `main` (NORMAS.md). Cuando un punto se
decide, se marca **Resuelto** con la fecha y la decisión, y el código o el ADR se ajustan.

| Id | Qué falta decidir | Quién decide | Valor provisional | Detalle |
| --- | --- | --- | --- | --- |
| D-01 | Cómo excluir `dev-notas/` del pull request a `main` | Carlos | Rama de release con `git rm -r dev-notas` y `merge -s ours` de vuelta a `cc/dev` | `guia-de-pruebas.md`, sección "Cómo preparar el pull request" |
