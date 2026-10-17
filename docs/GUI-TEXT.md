# Windows GUI text and feature review

The Windows interface uses the Fluent Desk layout. The native Windows title bar
remains available. The application uses the installed Segoe UI font when available
and retains its bundled fallback fonts. The light, dark, and system themes remain
available.

## Text rules

The reference is [ASD-STE100 Issue 9](https://www.asd-ste100.org/), dated January 15,
2025. The review uses Part 1 and the approved meanings and parts of speech in Part 2.
The official PDF is a reference, not a distributed application resource.

- Give one instruction in each sentence. Use the imperative for an action.
- Use 20 words or less in an instruction. Use 25 words or less in a description.
  The shared text catalog uses the stricter 20-word limit for both.
- Use active voice, simple verb forms, and American spelling.
- Use one term for one function. Do not add slogans, promotional text, or idioms.
- Use approved dictionary words with their approved meanings and parts of speech.
  For example, use **check** as a noun: “Do the wallet check.” Do not use it as a verb.
- Use only the technical nouns and computer-process verbs defined below when the
  general dictionary does not express the product operation.
- Put optional explanations in tooltips. Keep required input rules, errors,
  operation status, and cautions visible. A tooltip also opens when its control
  has keyboard focus. Select a question-mark button to open its explanation.
  Information buttons have accessible names.
- Keep the full procedure and the term descriptions available in the offline Help
  window. Do not put interactive controls in a tooltip.

This tooltip policy follows [Microsoft's Windows tooltip guidance](https://learn.microsoft.com/en-us/windows/apps/develop/ui/controls/tooltips).

The shared instruction catalog is `src/gui_text.rs`. Its regression check limits
sentence length. Sentence length alone does not prove compliance. Review word
meaning, grammar, technical terminology, and the actual operation after text changes.
Do not claim ASD certification or endorsement.

## Product terminology

These technical nouns refer to computer systems, cryptography, mathematics, or
official interface names. They are used under rules 1.5 through 1.11. Plural forms
refer to more than one instance of the same item.

| Term | Product meaning |
|---|---|
| application | The Vanity Pro program. |
| application run | The period from application start to application close. This differs from a search session. |
| address; address prefix; address type | The blockchain account identifier, its required first characters, and its encoding profile. |
| pattern; address suffix | The required address characters, including the prefix and any required last characters. |
| address profile; blockchain; mainnet; network | A supported combination of blockchain and address format on its production network. |
| session; session folder; recovery files | The search job and its encrypted recovery assets in a local directory. |
| wallet; encrypted wallet; native import file | The generated key material, its password-encrypted recovery file, and its optional software-specific plaintext import file. |
| seed; random seed; public key; private key; key ownership | Cryptographic key material and proof that the recovered private key controls the address. |
| split-key search; private share | Public-key search on a helper computer, followed by local private-key combination on the owner computer. The encrypted private share stays with the owner. |
| owner; helper; public request; search result | The private-share holder, the search operator, the public search specification, and the helper's public candidate record. |
| search strategy; transformation; enumeration | The saved mapping from work positions to public points, including supported negation and endomorphism branches. |
| wallet password; session password; private share password | The separate passwords for the exported wallet, local search recovery assets, and encrypted owner share. |
| split-key metadata | The saved public request, role binding, and imported result records in a split-key session folder. |
| character; character set; letter case; lowercase; hexadecimal | Address-input units and their encoding constraints. |
| match; search attempt; candidate; search speed; expected attempts; mean search time | Agreement with the complete address pattern, one search calculation, a candidate key/address, throughput, and mathematical expectations. |
| probability; probability interval; sample | Mathematical quantities used for the statistical search estimate. |
| CPU; GPU; OpenCL; worker; compute mode; batch; batch inversion | Processor types, their search software, and the arithmetic work allocation. |
| checkpoint; progress; event log; diagnostic output | Stored public search state, measurements, and diagnostic records. |
| file; folder; local folder; removable drive; network folder; cloud placeholder | Filesystem objects and the supported or excluded storage locations. |
| cache; calibration; kernel; driver | Saved validated compute settings, hardware measurements, compute-program resources, and device software. |
| field; dialog; button; settings; preferences; theme; tooltip | Standard computer-interface objects. |
| native import format; JSON; Web3 V3; WIF; descriptor; keypair; checksum | Wallet file formats and cryptographic encoding terms. |
| EVM; Ed25519; secp256k1; XRPL SDK; XRP family seed; Core wallet; Wart Dapp; privateKey | Industry or product names, algorithms, and exact import-field identifiers. |
| Search; Sessions; New search; Find address; Resume; Save wallet; Do wallet check; Copy address; Settings; Diagnostics; Help | Exact interface names. Use the displayed name in an instruction. |

## Technical verbs

These verbs refer only to the specified computer or cryptographic process under
rule 1.12. They are not substitutes for general dictionary verbs in other contexts.
Their simple present, simple past, and participle forms keep the same meaning.

| Verb | Restricted meaning |
|---|---|
| enter; type; paste | Put characters into a computer input field. |
| copy | Put the public address on the Windows clipboard. |
| save | Write a file or preferences to persistent storage. This does not mean merely “keep.” |
| open; close | Display or dismiss a window, dialog, file, or folder. |
| encrypt; decrypt | Apply or reverse the password-based encryption of cryptographic key material. |
| export; import | Write or read a wallet, public request, or public search result in its specified file format. |
| combine | Calculate the final private key from the encrypted private share and the verified search result inside KeyManager. |
| create | Make a new split-key request and its encrypted private share. Used in the Create request control. |
| delete | Remove a session's filesystem contents. |
| enable; disable | Permit or prevent a compute device or control from operation. |
| validate | Compare a compute implementation with independent reference results. |
| detect | Obtain CPU and GPU hardware information. |
| pause; resume | Stop a search with retained recovery assets, or continue that search. |

Use **make** instead of general **create**, **complete** instead of **finish**,
and **necessary** instead of **need** or **require**. Use **do** for a benchmark,
self-test, or check. Use **calculate** for address reconstruction.

Split-key control names are exact interface names: **Split-key search**,
**Create request**, **Import search request**, **Start search**, **Save private share**,
**Save public request**, **Save search result**, **Import search result**,
**Combine and save wallet**, and **Unlock private share**.

## Core function coverage

| Function | GUI location |
|---|---|
| All 18 mainnets and 21 address profiles | Search: Blockchain and Address type. |
| Split-key request creation without hardware calibration | Split-key search: Create request. |
| Public request preview and calibrated helper search | Split-key search: Import search request, then Start search. |
| Public request and result transfer | Owner: Save public request; helper: Save search result. |
| Private share combination and encrypted wallet verification | Owner: Import search result, then Combine and save wallet. |
| Session roles and role-specific recovery | Sessions cards, selected session, and Recovery files. |
| Format-specific validation and case handling | Address prefix field and visible character rules. |
| Expected attempts, measured mean time, sampled probability intervals | Search configuration and its estimate help. |
| Automatic, CPU-only, and OpenCL-only search | Compute mode; Ed25519 forces CPU-only. |
| CPU worker count, maximum batch size, time limit, enabled devices | Settings: Compute preferences. |
| Session password and confirmation before key generation | Find address: session password dialog. |
| Live rate, attempt count, elapsed time, statistical probability | Active session. |
| Pause, resume, stop, and Ed25519 password resume | Active session controls. |
| Per-device statistics and errors | Device details. |
| Session discovery, history, selection, and refresh | Sessions and the sidebar. |
| Independent ownership check and encrypted wallet export | Match found: Save wallet. |
| Copy only after the wallet check in the current run | Saved wallet: Copy address. |
| Reopen an export record and check its actual file | Saved export record: Do wallet check. |
| Additional encrypted copy of the same wallet | Save new encrypted copy. |
| Explicit unencrypted native import | Native import file, with a visible caution and password dialog. |
| Session and wallet folders | Session details, wallet actions, and Settings. |
| Seed, job, checkpoint, result, and Ed25519 winning-seed recovery | Recovery files and Help. |
| Typed confirmation for permanent session removal | Delete session beside Pause, Resume, and Stop; Delete session on each card in Sessions. |
| Hardware information and benchmark | Diagnostics: Detect hardware and Do benchmark. |
| Recalibration with the displayed compute preferences | Settings: Recalibrate hardware. Standard Ed25519 states that calibration is not necessary. |
| Session event log | Session details and actions: Read session log. Output opens in Diagnostics. |
| Storage paths, appearance, startup detection, nonsecret preference persistence | Settings. |
| Safe close during search or wallet operations | Close confirmation. |

Device names, addresses, paths, format identifiers, diagnostic JSON, and error
details are technical data. Preserve their exact content. The controlled prose
surrounds this data; it must not change a diagnostic's meaning.

## Current compute controls

The search form and split-key preview contain the compute-mode selector. All advanced compute controls are in Settings.
The application uses optimized compute paths. The retired `batched` preference is accepted only as a legacy Boolean and is not saved again.
Other preference fields remain strictly validated. CPU worker counts, device exclusions, custom batch limits, and time limits remain available.

Search startup retains its mandatory correctness checks. The desktop no longer exposes separate all-device self-tests or unused kernel-cache removal.
Recalibrate hardware uses the displayed Settings draft, selected profile, enabled devices, and backend.
A selected session retains its saved enumeration strategy. Skip tuning and Stop remain separate actions.
The standard Ed25519 implementation reports that calibration is not necessary. It does not claim a measured selection.

Probability and time estimates run in one public-only background task. Input changes retain only the latest pending pattern.
The GUI never calls sampled probability calculation directly from rendering, including the paused-session probability display.
The estimate area always contains two metrics and one short status row. Completion does not move the search or request action.
During calculation, the metrics show Calculating and the status identifies the work in progress. Controls remain available.
The question-mark button beside Expected attempts provides the sample count, model, and probability interval through hover or keyboard-focus help.
A failed sample source shows sampling unavailable; insufficient observations show no estimate.
