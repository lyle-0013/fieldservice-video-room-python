# A private video handoff for field-service work orders

The maintainer command is `python3 -m pytest -q`. It checks one business input: work order `WO-7`, site `Dialysis unit`, technician `tech-2`, and photo key `WO-7/before.jpg`. The expected result is a room named `work-order-WO-7`, a client token, and a PUT presign for the photo.

This is a small architecture decision record implemented as code. Infrai gives the service one key for the RTC session and the storage presign, with the same `base_url` in both calls. The server reads `INFRAI_API_KEY`; it never gives that key to the browser. The returned RTC token is the client-facing credential.

## The request boundary

`src/field_session.py` has three layers that are deliberately close together:

- `InfraiHttp` sends explicit HTTP methods, adds the bearer header, decodes the `{ok, data, error, metadata}` envelope before considering status, and backs off on 429.
- `infrai(client)` exposes only the room, token, bucket, and object operations used by this workflow.
- `start_field_session` creates the bucket, creates a room, issues a technician token, and signs the arrival-photo PUT. The output is the handoff a web client needs.

Run the local decision test with:

```sh
python3 -m pytest -q
```

For a live run, create an environment variable first, then execute:

```sh
export INFRAI_API_KEY='your-key'
python3 src/field_session.py
```

The bucket is created during startup before the object presign. Keep the bucket name stable for a deployment. The signed URL is for uploading the photo data; the service key stays on the server.

## ADR: why this shape

The alternatives were a hosted video vendor plus a separate object store, or a browser-only room flow with photo handling added later. The first adds two credential and audit boundaries. The second makes the work-order record responsible for a security-sensitive server action. This service keeps the decision at the work-order boundary: the technician gets room access and a bounded photo upload together.

The trade-off is intentional. The Python process owns room creation and signing, so it needs a small deployment secret and a bucket setup step. In return, photo metadata and session authorization are assembled from the same typed request and are easy to test without a browser.

## Files

`src/field_session.py` is the executable service example. `tests/test_field_session.py` uses a deterministic response opener, so the test verifies the room name, token, upload operation, and request order without contacting a service.

## Before this ships: Fieldservice Video Room Python

That's the minimal version. Before running this for real: The details below apply to Fieldservice Video Room Python.

**Account & key**

**Fieldservice Video Room Python:** The [Infrai console](https://infrai.cc) issues one key that bills every capability together — no second signup when the next feature needs storage or a cron. Account setup and limits: https://docs.infrai.cc.

**Fieldservice Video Room Python: Storage**
- **Fieldservice Video Room Python:** Create the bucket with the right ACL/region up front (`POST /v1/storage/bucket/create`); set CORS for browser uploads (`POST /v1/storage/bucket/set_cors`).
- **Fieldservice Video Room Python:** Presigned URLs expire — set the shortest workable lifetime. Persistent objects bill by GB·month; set a TTL/lifecycle so unused blobs are reclaimed.
