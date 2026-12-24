# Matriz de permisos de la API

Quién puede usar cada operación de `/api/v1`. "sí" quiere decir que el rol pasa el control
de acceso (la operación puede responder después 404 o 422 según los datos); "no", que
responde 403. Sin sesión, todo responde 401 salvo `POST /auth/login`, `POST /auth/refresh`
y `GET /config/public`. `POST /auth/logout` lo usa cualquier sesión.

Este archivo lo comprueba `backend/tests/test_route_permissions.py`: si una ruta o un
permiso cambia, la prueba falla. Para regenerarlo, correr la prueba con
`UPDATE_PERMISSION_MATRIX=1`.

| Operación | admin | odontólogo | recepción | soporte |
| --- | --- | --- | --- | --- |
| `GET /agenda/appointments` | sí | sí | sí | no |
| `POST /agenda/appointments` | sí | sí | sí | no |
| `GET /agenda/appointments/{appointment_id}` | sí | sí | sí | no |
| `PATCH /agenda/appointments/{appointment_id}` | sí | sí | sí | no |
| `POST /agenda/appointments/{appointment_id}/reschedule` | sí | sí | sí | no |
| `POST /agenda/appointments/{appointment_id}/status` | sí | sí | sí | no |
| `GET /agenda/availability` | sí | sí | sí | no |
| `GET /agenda/dentists/{dentist_id}/schedule` | sí | sí | sí | no |
| `PUT /agenda/dentists/{dentist_id}/schedule` | sí | no | no | no |
| `GET /agenda/rooms` | sí | sí | sí | no |
| `POST /agenda/rooms` | sí | no | no | no |
| `PATCH /agenda/rooms/{room_id}` | sí | no | no | no |
| `GET /alerts` | sí | sí | sí | no |
| `POST /alerts/read-all` | sí | sí | sí | no |
| `POST /alerts/{alert_id}/read` | sí | sí | sí | no |
| `GET /audit-log` | sí | no | no | no |
| `POST /auth/change-password` | sí | sí | sí | sí |
| `GET /auth/me` | sí | sí | sí | sí |
| `GET /cash-closures` | sí | no | sí | no |
| `POST /cash-closures` | sí | no | sí | no |
| `GET /cash-closures/preview` | sí | no | sí | no |
| `GET /cash-closures/{closure_id}` | sí | no | sí | no |
| `GET /clinical/documents/{document_id}` | sí | sí | no | no |
| `POST /clinical/documents/{document_id}/void` | sí | sí | no | no |
| `GET /clinical/evolutions/{evolution_id}` | sí | sí | no | no |
| `POST /clinical/evolutions/{evolution_id}/addenda` | sí | sí | no | no |
| `GET /clinical/odontogram/versions/{version_id}` | sí | sí | no | no |
| `GET /clinical/patients/{patient_id}/documents` | sí | sí | no | no |
| `POST /clinical/patients/{patient_id}/documents` | sí | sí | no | no |
| `GET /clinical/patients/{patient_id}/evolutions` | sí | sí | no | no |
| `POST /clinical/patients/{patient_id}/evolutions` | sí | sí | no | no |
| `GET /clinical/patients/{patient_id}/odontogram` | sí | sí | no | no |
| `PUT /clinical/patients/{patient_id}/odontogram` | sí | sí | no | no |
| `GET /clinical/patients/{patient_id}/odontogram/history` | sí | sí | no | no |
| `GET /clinical/patients/{patient_id}/periodontogram` | sí | sí | no | no |
| `PUT /clinical/patients/{patient_id}/periodontogram` | sí | sí | no | no |
| `GET /clinical/patients/{patient_id}/periodontogram/history` | sí | sí | no | no |
| `GET /clinical/patients/{patient_id}/plans` | sí | sí | sí | no |
| `POST /clinical/patients/{patient_id}/plans` | sí | sí | no | no |
| `GET /clinical/periodontogram/versions/{version_id}` | sí | sí | no | no |
| `GET /clinical/plans/{plan_id}` | sí | sí | sí | no |
| `PATCH /clinical/plans/{plan_id}` | sí | sí | no | no |
| `POST /clinical/plans/{plan_id}/items` | sí | sí | no | no |
| `DELETE /clinical/plans/{plan_id}/items/{item_id}` | sí | sí | no | no |
| `PATCH /clinical/plans/{plan_id}/items/{item_id}` | sí | sí | no | no |
| `GET /clinical/procedures` | sí | sí | sí | no |
| `POST /clinical/procedures` | sí | no | no | no |
| `PATCH /clinical/procedures/{procedure_id}` | sí | no | no | no |
| `GET /directory/dentists` | sí | sí | sí | sí |
| `GET /images/{image_id}` | sí | sí | sí | no |
| `PATCH /images/{image_id}` | sí | sí | sí | no |
| `GET /images/{image_id}/content` | sí | sí | sí | no |
| `POST /images/{image_id}/delete` | sí | no | no | no |
| `GET /inventory/items` | sí | sí | sí | no |
| `POST /inventory/items` | sí | no | sí | no |
| `GET /inventory/items/{item_id}` | sí | sí | sí | no |
| `PATCH /inventory/items/{item_id}` | sí | no | sí | no |
| `POST /inventory/items/{item_id}/archive` | sí | no | no | no |
| `POST /inventory/items/{item_id}/movements` | sí | sí | sí | no |
| `GET /inventory/movements` | sí | sí | sí | no |
| `GET /inventory/summary` | sí | sí | sí | no |
| `GET /notifications` | sí | no | no | no |
| `POST /notifications/test-email` | sí | no | no | no |
| `POST /notifications/{message_id}/retry` | sí | no | no | no |
| `GET /patients` | sí | sí | sí | no |
| `POST /patients` | sí | sí | sí | no |
| `DELETE /patients/{patient_id}` | sí | no | no | no |
| `GET /patients/{patient_id}` | sí | sí | sí | no |
| `PATCH /patients/{patient_id}` | sí | sí | sí | no |
| `GET /patients/{patient_id}/account` | sí | sí | sí | no |
| `GET /patients/{patient_id}/consents` | sí | sí | sí | no |
| `POST /patients/{patient_id}/consents` | sí | sí | sí | no |
| `GET /patients/{patient_id}/history` | sí | sí | sí | no |
| `PUT /patients/{patient_id}/history` | sí | sí | sí | no |
| `GET /patients/{patient_id}/images` | sí | sí | sí | no |
| `POST /patients/{patient_id}/images` | sí | sí | sí | no |
| `GET /patients/{patient_id}/payments` | sí | sí | sí | no |
| `POST /patients/{patient_id}/restore` | sí | no | no | no |
| `GET /payments` | sí | sí | sí | no |
| `POST /payments` | sí | sí | sí | no |
| `GET /payments/{payment_id}` | sí | sí | sí | no |
| `GET /payments/{payment_id}/receipt` | sí | sí | sí | no |
| `POST /payments/{payment_id}/void` | sí | no | no | no |
| `GET /reports/appointments` | sí | sí | no | no |
| `GET /reports/income` | sí | no | no | no |
| `GET /reports/patients` | sí | sí | no | no |
| `GET /roles` | sí | no | no | no |
| `GET /users` | sí | no | no | no |
| `POST /users` | sí | no | no | no |
| `PATCH /users/{user_id}` | sí | no | no | no |
| `POST /users/{user_id}/activate` | sí | no | no | no |
| `POST /users/{user_id}/deactivate` | sí | no | no | no |
| `POST /users/{user_id}/reset-password` | sí | no | no | no |
| `POST /users/{user_id}/unlock` | sí | no | no | no |
