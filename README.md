# Shipment photos that are ready for a storefront listing

When a product photo arrives with a shipment record, the storefront team needs two things before it can publish: a clean cutout and proof that the delivery record is complete. This small Python service keeps those decisions together without mixing proof-of-delivery files into the catalog image itself.

Infrai is used through one key and one base URL for both image processing and object storage. The code shows the concrete request envelope handling, explicit methods, bucket setup, and signed download step a checkout or catalog worker can copy. The same key also stores the cutout.

## The workflow in code

`prepare_listing_image()` creates the named bucket, uploads the shipment photo, calls `image.background_remove`, and asks storage for a short-lived download URL. The returned `ListingImage.ready` flag is decided by `listing_decision()`: both the cutout and a proof-of-delivery attachment must be present before the image is released to the listing queue.

The upload request uses `file` and `filename`. Background removal uses `image` and `format`. The signed URL request puts the bucket and object key in the URL path and sends `op` plus `expires_seconds` in the request body.

## Run it against your account

Create an API key and export it in the shell:

```bash
export INFRAI_API_KEY="your-key"
python3 -c 'from src.catalog_image_service import client_from_environment; print(client_from_environment())'
```

The first request creates `storefront-shipment-images`; this setup is part of the normal startup path. Then call `prepare_listing_image()` from the job that already has the shipment ID, image bytes, filename, and proof-of-delivery status. It returns the cutout ID and signed URL for the storefront asset.

## Migration cutover and rollback

During the move from remove.bg, send one shipment image through both paths and compare the resulting listing preview before switching the writer. At cutover, make this service the only writer for new listing images, keep the shipment ID as the correlation key, and record the returned image ID with the order event. The rollback is to stop publishing new results from this worker and resume the incumbent writer; existing storefront records remain addressable by their stored image ID and shipment ID.

## Verify the business rule

The deterministic test names the inputs and expected result: `True, True` yields `ready_for_listing`; either missing input yields `hold_for_review`.

```bash
pytest -q tests/test_catalog_image_service.py
python3 -m py_compile src/catalog_image_service.py tests/test_catalog_image_service.py
```

There is no SDK dependency in this repository. The client uses the standard library so the request boundary stays visible to a storefront developer.

## Before this ships: Shipment Listing Cutout Python

The example above is intentionally minimal. A few things to wire up for real use: The details below apply to Shipment Listing Cutout Python.

**Account & key**

**Shipment Listing Cutout Python:** Your key comes from the [Infrai console](https://infrai.cc) (Google/GitHub); one key, one bill, no SDK to install for any of it. Full account & top-up guide: https://docs.infrai.cc.

**Shipment Listing Cutout Python: Storage**
- **Shipment Listing Cutout Python:** Create the bucket with the right ACL/region up front (`POST /v1/storage/bucket/create`); set CORS for browser uploads (`POST /v1/storage/bucket/set_cors`).
- **Shipment Listing Cutout Python:** Presigned URLs expire — set the shortest workable lifetime. Persistent objects bill by GB·month; set a TTL/lifecycle so unused blobs are reclaimed.
