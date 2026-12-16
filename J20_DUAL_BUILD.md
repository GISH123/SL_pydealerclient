# J20 BAC dual-model build

Use the Dual branch with Python 3.10 on Windows and the team's existing PyInstaller 6.5.0 / TensorFlow 2.10.1 build environment, including the CUDA libraries required by ImageDetector_Latency.spec. Dependencies are listed in requirements.txt.

Put approved, unpacked SavedModels under models/saved_model (green_v4, 1-4) and models/saved_model_horizontal (E49, 5-6). Both use numeric_folder_lexicographic. Keep model weights, table XML, passwords, and private keys out of Git. Use a clean source checkout without a certs directory. Alternative paths are supported with --base and --horizontal.

From the repository root run `python -B build_dual.py`. This calls the repository's ImageDetector_Latency.spec directly. Its normal version.txt increment applies. Build products, input hashes, CPU test logs and pass.json are under the drive root in J20/J20_*. Keep the complete onedir output including _internal and models. The offline test uses synthetic inputs for routes and Python/EXE parity only. Recheck the built EXE using `--j20-selftest`.

The normal entry starts the actual client. Before a separately authorized integration run supply config.xml next to the EXE plus models/videolist.xml, models/score-threshold.xml, and the table's own position XML. Set BAC, onelabel=1 and numeric_folder_lexicographic. Do not use offline_check XML as live configuration. No service, camera, live accuracy, GPU or latency test is implied by CPU PASS.


## External configuration
Run python -B build_dual.py --output D:\J20 from the repository root.
The builder sets J20_DUAL_EXTERNAL_CONFIG only for its PyInstaller subprocess.
On the internal spec this skips the legacy post-COLLECT block. The builder copies the two verified model directories separately.
Direct spec builds keep the original post-COLLECT behavior.
Use the complete dist application folder. Run the EXE with --j20-selftest for offline testing.
Before normal startup, provide config.xml beside the EXE, plus models/videolist.xml,
models/score-threshold.xml and the position XML for that table. Match the video ID
and position path. Do not use the synthetic offline_check directory as site configuration.

## BAC XML routing
For BAC onelabel=1 set this element in models/videolist.xml

~~~xml
<dnn model="./models/saved_model" model_horizontal="./models/saved_model_horizontal"/>
~~~

Slots 1-4 use model and 5-6 use model_horizontal. Omit model_horizontal for single model.
Empty, missing-on-disk or same-directory horizontal models fail startup in dual mode.
J20_BAC_HORIZONTAL_MODEL is no longer used. Resolve relative paths from the EXE
directory or the source working directory. Run python -B build_dual.py --output D:\J20
for dual packaging. The offline fixture has its own XML. Supply site XML separately.
Check the BAC dual model ready log before starting a test round.
