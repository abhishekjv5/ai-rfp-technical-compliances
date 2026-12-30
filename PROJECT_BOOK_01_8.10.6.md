# Project Book 01 / 8.10.6
## Additional format security review

The RFP and OEM upload paths retain PDF, DOCX, XLSX, TXT, CSV, PPTX, PNG,
JPEG and TIFF. JPEG and TIFF each have two extensions. No new formats
were enabled. Existing stored files were left untouched.

### Shared Office checks

FileValidationService now rejects ambiguous ZIP part names before parsing
DOCX, XLSX and PPTX. Checks cover backslashes, empty or dot segments,
parent references, colons, filename rewriting and case-insensitive
collisions including file and directory aliases. Normal directory entries
are permitted. Required parts still use exact names. The PPTX validator
relies on this shared preflight and retains its format-specific checks.

Some previously accepted DOCX and XLSX files may require re-export from
the authoring application. Keep originals unchanged for provenance.

### Decisions for future support

| Deferred inputs | Prerequisites for reconsideration |
| --- | --- |
| HTML and SVG | Inert extraction, no scripts or external fetches, safe previews |
| EML and MSG | Bound nested messages, decoded sizes and attachments, validate each child and retain parent references |
| ZIP, RAR and 7z | Isolated unpacking, shared budgets across all children, path and link controls, independent validation of every child |
| Legacy DOC, XLS and PPT | Isolated conversion with no network or macro execution, resource limits, original and derivative provenance |
| Macro-enabled Office and executables | Keep blocked under the current document-only business scope |

The extension policy governs upload eligibility. Plain text can contain
markup. Treat it as untrusted data throughout rendering and AI extraction.
The shared archive checks do not extend all PPTX-specific active content
checks to Word and Excel. Parser isolation, malware scanning, authenticated
downloads and safe output encoding remain separate work before deployment.
See the [OWASP File Upload Cheat Sheet](https://cheatsheetseries.owasp.org/cheatsheets/File_Upload_Cheat_Sheet.html).

### Verification

tests/unit/test_upload_policy.py covers 18 Office path cases and 15 blocked
extensions. Full backend run recorded 1,537 passes, two existing dependency
warnings and 97% rounded coverage. All nine tables in rfpdb_test were empty
before and after the run. These checks used synthetic data.
