# H14 audit before implementation

Fetched development 3e1c8888985608d717d518fd717fdbbe2212db12 and main 72029fa8af4a99d7463fe53a16cda5e23b6f5b9f. Main advanced from ac3e31c. Trees match. Default pytest passed 37 with two optional PostgreSQL skips.

- Gateway approach and offline returns retain failed. Stops race the worker cleanup. The API already checks durable window counts and rejects inactive telemetry. Preserve both.
- Paho 2.2.0 _handle_publish automatically sends QoS 1 PUBACK after callback return, including caught storage failures. Publish rc is local. No device receipt exists. The SQL request lease guards HTTP retries only. Gateway duplicate memory dies on restart.
- Group splitting exists. Forest.predict bypasses Engine quality, threshold and eligibility gates. Preserve the shared decision code.
- Work in order on terminal outcomes, delivery evidence, persistence, evaluation, regression and release. Keep traction disabled throughout.
With PM_TEST_PG enabled all 39 baseline tests passed.
