# Medical cold-chain evidence: current coverage and next steps

The incident export is a temperature-monitoring and operator-response record for a refrigerator. It is not a complete medical-product quality record and does not by itself demonstrate ISO or regulatory conformity.

## Select the applicable framework

- **Medical devices:** ISO 13485:2016 is the current confirmed edition for quality-management systems used by organizations involved with medical devices and related services. It is relevant when the organization’s scope is medical-device design, production, installation, servicing, or a related supplier activity. [ISO 13485](https://www.iso.org/standard/13485)
- **Medicines:** distribution and storage controls are generally framed through applicable Good Distribution Practice and local pharmaceutical regulation. The European Commission GDP guideline, for example, calls for maintaining required transport/storage conditions and investigating temperature excursions. Applicability depends on where the organization operates. [EU GDP guideline](https://health.ec.europa.eu/system/files/2016-11/2013_c343_01_en_0.pdf)
- **Vaccines:** WHO guidance emphasizes accurate, systematic temperature records, regular review, and appropriate action when a problem is identified. [WHO vaccine temperature-monitoring guidance](https://iris.who.int/bitstream/handle/10665/183583/WHO_IVB_15.04_eng.pdf?sequence=1)

These categories can overlap. The organization’s quality lead and certification body should confirm the relevant standard, product scope, jurisdiction, and record-retention rules.

## What this application can currently evidence

- Refrigerator identifier and incident boundaries.
- Incident-linked temperature readings, thresholds, measured and received timestamps, and test/live flags.
- Notification recipients, delivery and acknowledgement states, operator acknowledgements, comments, and linked audit events.
- A printable timeline and export checksums that help detect file changes after download.

## Records that still need a controlled source

| Evidence | Current application coverage | Useful record to link or add |
| --- | --- | --- |
| Product identity and traceability | No product or stock data | Product name/code, batch/lot, expiry, quantity, and which refrigerator/location held it during the excursion |
| Excursion impact and disposition | Incident status and operator messages only | Quarantine/release/discard decision, rationale, affected lots, responsible authorized person, approval time, and supporting evidence |
| Corrective and preventive action | No CAPA workflow | Investigation, cause, corrective action, owner, due date, verification of effectiveness, and closure approval |
| Measurement equipment assurance | Refrigerator readings are stored; calibration and asset records are not | Sensor/device asset ID, calibration or verification status, certificate/reference, due date, maintenance, and replacement history |
| Review and retention | Export records are downloadable | Controlled review/sign-off, retention period, access history, and a protected source copy of each issued evidence package |

Until these links exist, describe the ZIP as **temperature incident and response evidence**. Keep product-lot disposition, equipment calibration, procedures, and CAPA records in the organization’s controlled quality system and reference their IDs from incident comments or associated documents.
