# Security audit: every API route

Written by `tests/test_security_audit.py` (set SECURITY_AUDIT_REPORT=docs/SECURITY_AUDIT.md and run it). Two lecturers sign up; the owner has a course, a deck, a video project and a finished run with files. Every route the app serves is called by an anonymous caller and, on routes naming the owner's work or an admin route, by the other lecturer.

- Routes audited: 121; public by design: 9.
- Anonymous caller refused on every other route: True.
- Owner-scoped or admin routes tried by the other lecturer: 90; all refused: True.
- Owner's database rows and stored files unchanged afterwards: True.

| Method | Route | Public | Anonymous | Other lecturer |
| --- | --- | --- | ---: | ---: |
| GET | `/api/v1/admin/costs` |  | 401 | 403 |
| GET | `/api/v1/admin/errors` |  | 401 | 403 |
| GET | `/api/v1/admin/months` |  | 401 | 403 |
| GET | `/api/v1/admin/runs` |  | 401 | 403 |
| GET | `/api/v1/admin/runs/{run_id}` |  | 401 | 403 |
| GET | `/api/v1/admin/runs/{run_id}/file` |  | 401 | 403 |
| GET | `/api/v1/admin/settings` |  | 401 | 403 |
| PATCH | `/api/v1/admin/settings` |  | 401 | 403 |
| GET | `/api/v1/admin/templates` |  | 401 | 403 |
| POST | `/api/v1/admin/templates` |  | 401 | 403 |
| POST | `/api/v1/admin/templates/generate` |  | 401 | 403 |
| GET | `/api/v1/admin/templates/instructions` |  | 401 | 403 |
| POST | `/api/v1/admin/templates/preview` |  | 401 | 403 |
| DELETE | `/api/v1/admin/templates/{template_id}` |  | 401 | 403 |
| GET | `/api/v1/admin/templates/{template_id}` |  | 401 | 403 |
| PATCH | `/api/v1/admin/templates/{template_id}` |  | 401 | 403 |
| POST | `/api/v1/admin/templates/{template_id}/check` |  | 401 | 403 |
| POST | `/api/v1/admin/templates/{template_id}/publish` |  | 401 | 403 |
| POST | `/api/v1/admin/templates/{template_id}/unpublish` |  | 401 | 403 |
| GET | `/api/v1/admin/users` |  | 401 | 403 |
| PATCH | `/api/v1/admin/users/{user_id}` |  | 401 | 403 |
| POST | `/api/v1/auth/forgot-password` | yes | 422 |  |
| POST | `/api/v1/auth/login` | yes | 422 |  |
| POST | `/api/v1/auth/logout` | yes | 403 |  |
| POST | `/api/v1/auth/refresh` | yes | 403 |  |
| POST | `/api/v1/auth/reset-password` | yes | 422 |  |
| POST | `/api/v1/auth/signup` | yes | 422 |  |
| POST | `/api/v1/colors/check` |  | 401 |  |
| GET | `/api/v1/courses` |  | 401 |  |
| POST | `/api/v1/courses` |  | 401 |  |
| DELETE | `/api/v1/courses/{course_id}` |  | 401 | 404 |
| GET | `/api/v1/courses/{course_id}` |  | 401 | 404 |
| PATCH | `/api/v1/courses/{course_id}` |  | 401 | 404 |
| POST | `/api/v1/courses/{course_id}/extract-style` |  | 401 | 404 |
| DELETE | `/api/v1/courses/{course_id}/logo` |  | 401 | 404 |
| GET | `/api/v1/courses/{course_id}/logo` |  | 401 | 404 |
| PUT | `/api/v1/courses/{course_id}/logo` |  | 401 | 422 |
| POST | `/api/v1/courses/{course_id}/logo/background` |  | 401 | 422 |
| DELETE | `/api/v1/courses/{course_id}/logo/cover` |  | 401 | 404 |
| GET | `/api/v1/courses/{course_id}/logo/cover` |  | 401 | 404 |
| POST | `/api/v1/decks` |  | 401 |  |
| GET | `/api/v1/decks/{deck_id}` |  | 401 | 404 |
| GET | `/api/v1/decks/{deck_id}/chapters` |  | 401 | 404 |
| POST | `/api/v1/decks/{deck_id}/recommend-plan` |  | 401 | 404 |
| GET | `/api/v1/decks/{deck_id}/slides/{number}/picture` |  | 422 | 422 |
| GET | `/api/v1/health` | yes | 200 |  |
| GET | `/api/v1/health/ready` | yes | 200 |  |
| GET | `/api/v1/me` |  | 401 |  |
| PATCH | `/api/v1/me` |  | 401 |  |
| POST | `/api/v1/me/password` |  | 401 |  |
| DELETE | `/api/v1/me/photo` |  | 401 |  |
| GET | `/api/v1/me/photo` |  | 401 |  |
| POST | `/api/v1/me/photo` |  | 401 |  |
| GET | `/api/v1/me/usage` |  | 401 |  |
| GET | `/api/v1/me/usage/details` |  | 401 |  |
| GET | `/api/v1/palettes` |  | 401 |  |
| GET | `/api/v1/projects` |  | 401 |  |
| POST | `/api/v1/projects` |  | 401 |  |
| POST | `/api/v1/projects/estimate` |  | 401 |  |
| DELETE | `/api/v1/projects/{project_id}` |  | 401 | 404 |
| GET | `/api/v1/projects/{project_id}` |  | 401 | 404 |
| PATCH | `/api/v1/projects/{project_id}` |  | 401 | 422 |
| GET | `/api/v1/projects/{project_id}/academic-review` |  | 401 | 404 |
| POST | `/api/v1/projects/{project_id}/academic-review/items/{item_id}/decide` |  | 401 | 422 |
| POST | `/api/v1/projects/{project_id}/academic-review/items/{item_id}/reverify` |  | 401 | 404 |
| GET | `/api/v1/projects/{project_id}/academic-review/report` |  | 401 | 404 |
| GET | `/api/v1/projects/{project_id}/editor` |  | 401 | 404 |
| POST | `/api/v1/projects/{project_id}/editor/ai-text/{text_id}/approve` |  | 401 | 422 |
| POST | `/api/v1/projects/{project_id}/editor/ai-text/{text_id}/revoke` |  | 401 | 422 |
| POST | `/api/v1/projects/{project_id}/editor/checks/accept` |  | 401 | 422 |
| GET | `/api/v1/projects/{project_id}/editor/download` |  | 401 | 422 |
| POST | `/api/v1/projects/{project_id}/editor/edits` |  | 401 | 422 |
| POST | `/api/v1/projects/{project_id}/editor/figures/{figure_id}/animate` |  | 401 | 404 |
| POST | `/api/v1/projects/{project_id}/editor/figures/{figure_id}/background` |  | 401 | 422 |
| POST | `/api/v1/projects/{project_id}/editor/figures/{figure_id}/checked` |  | 401 | 404 |
| POST | `/api/v1/projects/{project_id}/editor/figures/{figure_id}/choice` |  | 401 | 422 |
| POST | `/api/v1/projects/{project_id}/editor/figures/{figure_id}/crop` |  | 401 | 422 |
| POST | `/api/v1/projects/{project_id}/editor/figures/{figure_id}/cut` |  | 401 | 422 |
| POST | `/api/v1/projects/{project_id}/editor/figures/{figure_id}/look` |  | 401 | 422 |
| POST | `/api/v1/projects/{project_id}/editor/figures/{figure_id}/numbers` |  | 401 | 422 |
| POST | `/api/v1/projects/{project_id}/editor/figures/{figure_id}/picture` |  | 401 | 404 |
| POST | `/api/v1/projects/{project_id}/editor/figures/{figure_id}/picture-prompt` |  | 401 | 404 |
| POST | `/api/v1/projects/{project_id}/editor/figures/{figure_id}/redraw` |  | 401 | 404 |
| POST | `/api/v1/projects/{project_id}/editor/lines` |  | 401 | 422 |
| POST | `/api/v1/projects/{project_id}/editor/patch` |  | 401 | 422 |
| POST | `/api/v1/projects/{project_id}/editor/patch/accept` |  | 401 | 404 |
| POST | `/api/v1/projects/{project_id}/editor/patch/reject` |  | 401 | 404 |
| POST | `/api/v1/projects/{project_id}/editor/screens/{key}/reviewed` |  | 401 | 404 |
| POST | `/api/v1/projects/{project_id}/editor/screens/{key}/unreviewed` |  | 401 | 404 |
| POST | `/api/v1/projects/{project_id}/editor/slides/{number}/explain` |  | 401 | 404 |
| POST | `/api/v1/projects/{project_id}/editor/text` |  | 401 | 422 |
| POST | `/api/v1/projects/{project_id}/editor/text/check` |  | 401 | 422 |
| POST | `/api/v1/projects/{project_id}/editor/undo` |  | 401 | 404 |
| GET | `/api/v1/projects/{project_id}/figures/{figure_id}/{version}` |  | 422 | 422 |
| GET | `/api/v1/projects/{project_id}/originals/{number}` |  | 422 | 422 |
| GET | `/api/v1/projects/{project_id}/pages/{name}` |  | 422 | 422 |
| GET | `/api/v1/projects/{project_id}/pictures/{slide}` |  | 422 | 422 |
| GET | `/api/v1/projects/{project_id}/preview` |  | 422 | 422 |
| POST | `/api/v1/projects/{project_id}/rerun` |  | 401 | 422 |
| GET | `/api/v1/projects/{project_id}/run` |  | 401 | 404 |
| POST | `/api/v1/projects/{project_id}/run/cancel` |  | 401 | 404 |
| GET | `/api/v1/projects/{project_id}/screen-pictures/{screen}` |  | 422 | 422 |
| GET | `/api/v1/projects/{project_id}/setup` |  | 401 | 404 |
| GET | `/api/v1/projects/{project_id}/video` |  | 401 | 404 |
| POST | `/api/v1/projects/{project_id}/video/chapters/{number}/explanations/{text_id}/{decision}` |  | 401 | 404 |
| GET | `/api/v1/projects/{project_id}/video/chapters/{number}/file.{kind}` |  | 422 | 422 |
| GET | `/api/v1/projects/{project_id}/video/chapters/{number}/studio` |  | 401 | 404 |
| POST | `/api/v1/projects/{project_id}/video/chapters/{number}/studio/apply` |  | 401 | 422 |
| POST | `/api/v1/projects/{project_id}/video/chapters/{number}/studio/decision` |  | 401 | 422 |
| POST | `/api/v1/projects/{project_id}/video/chapters/{number}/studio/lock` |  | 401 | 422 |
| POST | `/api/v1/projects/{project_id}/video/chapters/{number}/studio/propose` |  | 401 | 422 |
| POST | `/api/v1/projects/{project_id}/video/chapters/{number}/studio/recheck` |  | 401 | 422 |
| POST | `/api/v1/projects/{project_id}/video/chapters/{number}/studio/reject` |  | 401 | 422 |
| GET | `/api/v1/search` |  | 401 |  |
| GET | `/api/v1/templates` |  | 401 |  |
| GET | `/api/v1/templates/drafts/{draft_id}/page` |  | 404 | 404 |
| GET | `/api/v1/templates/favorites` |  | 401 |  |
| GET | `/api/v1/templates/lesson/{template_id}/page` | yes | 200 |  |
| GET | `/api/v1/templates/{kind}/{template_id}/example` |  | 401 |  |
| DELETE | `/api/v1/templates/{kind}/{template_id}/favorite` |  | 401 |  |
| PUT | `/api/v1/templates/{kind}/{template_id}/favorite` |  | 401 |  |
