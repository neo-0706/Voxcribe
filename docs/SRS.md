# Voxcribe --- Software Requirements Specification (SRS)

**Version:** 1.0\
**Date:** 2026-12-29\
**Status:** Initial baseline

## 1. Introduction

### 1.1 Purpose

Voxcribe is a Python desktop application that captures live microphone
audio and converts speech into readable text in near real time. Its
primary languages are Persian and English, with automatic language
detection as a target capability.

### 1.2 Product vision

Provide a lightweight, reliable desktop voice-typing application that
displays recognized speech while the user is speaking and allows the
user to copy the resulting transcript.

### 1.3 Intended users

-   Users who want to dictate text instead of typing.
-   Persian- and English-speaking users.
-   Users who need a local desktop workflow.

### 1.4 Definitions

-   **Speech-to-Text (STT):** Conversion of spoken audio into text.
-   **Live transcription:** Processing successive audio segments during
    an ongoing recording session.
-   **Chunk:** A short segment of captured audio submitted for
    recognition.
-   **Partial text:** Provisional recognition output that may change.
-   **Final text:** Stable text committed to the transcript.
-   **Language detection:** Estimating the spoken language from audio.

## 2. Scope

### 2.1 In scope

-   Capture audio from a microphone.
-   Start and stop a transcription session.
-   Convert successive audio chunks into text.
-   Support Persian and English.
-   Provide automatic language detection.
-   Display recognized text in a desktop interface.
-   Copy the transcript to the clipboard.
-   Handle microphone, model-loading, and transcription errors
    gracefully.
-   Provide automated tests and a repeatable development workflow.

### 2.2 Out of scope for the initial release

-   Cloud accounts, user registration, and synchronization.
-   Speaker diarization and speaker identification.
-   Translation between Persian and English.
-   Audio/video file transcription as a primary workflow.
-   Mobile and web applications.
-   Automatic punctuation or text rewriting beyond the recognition
    model's output.
-   Guaranteed word-by-word streaming with zero latency.

## 3. Technology Baseline

-   Python 3.12
-   Faster-Whisper for speech recognition
-   sounddevice for microphone capture
-   NumPy for audio buffers and basic processing
-   PySide6 for the desktop interface
-   pydantic-settings for application configuration where configuration
    is needed
-   pytest for automated tests
-   Ruff for linting and formatting checks
-   PyInstaller for Windows packaging in the release phase
-   GitHub Actions for continuous integration

Use compatible, maintained dependency versions and document any
platform-specific limitations. Do not add frameworks or services without
a clear requirement.

## 4. High-Level Architecture

The application should use clear separation of responsibilities:

1.  **Audio Input/Capture:** Reads microphone samples through
    sounddevice.
2.  **Audio Buffering:** Buffers samples and produces appropriately
    sized chunks.
3.  **Audio Processing:** Validates and prepares audio data for
    recognition.
4.  **Speech Recognition Engine:** Wraps Faster-Whisper and returns
    recognized segments and language metadata.
5.  **Application/Session Layer:** Coordinates recording state, chunk
    processing, transcript updates, and errors.
6.  **Presentation Layer:** PySide6 interface. This is introduced in the
    GUI phase.
7.  **Configuration and Logging:** Centralized configuration and useful
    diagnostic logs.

### 4.1 Concurrency

Audio capture and speech recognition must not block the GUI thread. Use
a thread-safe queue and worker(s) or an equivalent simple,
well-justified concurrency design. Keep UI updates on the Qt main thread
through supported Qt signals/slots.

### 4.2 Audio flow

Microphone samples -\> buffer -\> audio chunks -\> recognition -\>
transcript updates -\> UI.

### 4.3 Recognition behavior

The first implementation may process short chunks sequentially. The
design should allow chunk duration and overlap to be tuned. Avoid
duplicate words at chunk boundaries where practical. Do not claim that
Whisper provides guaranteed word-by-word streaming; the product provides
near-real-time incremental transcription by repeatedly processing audio
chunks.

## 5. Functional Requirements

### FR-01: Microphone capture

The application shall capture audio from an available input device.

### FR-02: Recording control

The user shall be able to start and stop a recording/transcription
session.

### FR-03: Audio buffering

The system shall buffer incoming audio and expose chunks to the
recognition pipeline without losing the recording state.

### FR-04: Speech recognition

The system shall pass valid audio chunks to Faster-Whisper and obtain
recognized text.

### FR-05: Persian support

The system shall recognize Persian speech and display Persian output
correctly, including right-to-left text presentation in the GUI.

### FR-06: English support

The system shall recognize English speech and display English output
correctly.

### FR-07: Automatic language detection

The system shall support automatic language detection when the
recognition engine can determine the language. The application should
expose detected-language metadata to the application layer.

### FR-08: Incremental transcript

During an active session, the application shall append stable recognized
text to the transcript as chunks are processed. If provisional text is
shown, it must be visually or logically distinguishable from committed
text.

### FR-09: Copy transcript

The user shall be able to copy the transcript to the system clipboard.

### FR-10: Error reporting

The application shall report actionable errors for unavailable
microphones, permission/device failures, model-loading failures, and
recognition failures without crashing unnecessarily.

### FR-11: Session lifecycle

Stopping a session shall stop further capture, safely handle queued
audio according to the defined shutdown policy, and leave the transcript
available to the user.

### FR-12: Logging

The application shall log useful diagnostic information without logging
sensitive transcript content by default.

## 6. Non-Functional Requirements

### NFR-01: Responsiveness

Long-running operations, including model loading and recognition, shall
not freeze the desktop interface.

### NFR-02: Maintainability

Modules shall have clear responsibilities and avoid unnecessary
coupling.

### NFR-03: Testability

Core audio buffering, session coordination, and recognition integration
shall be designed so that tests can use mocked microphone input and a
mocked recognition engine.

### NFR-04: Reliability

The application shall handle common device and model errors gracefully
and release audio resources when a session ends.

### NFR-05: Performance

The application shall aim for near-real-time output on supported
hardware. Exact latency depends on model size, device, CPU/GPU
availability, and chunk configuration; performance targets must be
measured rather than assumed.

### NFR-06: Privacy

The initial design shall perform recognition locally using the
configured Faster-Whisper model. It shall not upload microphone audio to
a cloud service.

### NFR-07: Portability

The codebase should avoid unnecessary operating-system-specific
assumptions. The first packaged release targets Windows.

### NFR-08: Code quality

Use type hints where useful, Ruff checks, focused modules, and automated
tests. Avoid overengineering and unnecessary abstractions.

## 7. User Interface Requirements

The desktop interface, delivered in the GUI phase, shall include: - A
clear Start control. - A clear Stop control. - A visible
recording/processing state. - A transcript display area. - A Copy
Transcript control. - A visible error/status area. - Correct rendering
of Persian right-to-left and English left-to-right text.

The interface should remain simple and accessible. Visual polish must
not compromise responsiveness.

## 8. Language and Mixed-Speech Considerations

-   Persian and English are the required languages.
-   Automatic language detection is required as a supported mode.
-   Whisper language detection is generally performed over an audio
    segment; it is not guaranteed to identify every language switch
    within a sentence.
-   Mixed Persian-English speech must be tested with representative
    samples.
-   The system should allow per-chunk language detection or another
    documented strategy, but should avoid unstable language switching
    caused by very short or noisy chunks.
-   Recognition quality depends on microphone quality, noise, accent,
    model size, and hardware.

## 9. Development Phases

### Phase 1 --- Core Foundation

Create the repository structure, dependency/configuration baseline,
audio capture abstraction, audio buffering/chunking, Faster-Whisper
adapter, and a minimal testable command-line or development harness.
Verify that recorded/test audio can be transcribed in Persian and
English. Do not build the full desktop GUI in this phase.

### Phase 2 --- Live Transcription Pipeline

Connect continuous microphone capture to chunk buffering and sequential
recognition. Implement session lifecycle, queue handling, incremental
transcript events, language metadata, and safe stop/error behavior.
Validate near-real-time operation using a development harness. Do not
build the full GUI in this phase.

### Phase 3 --- Desktop GUI

Build the PySide6 interface and connect it to the live pipeline using
worker threads and Qt signals/slots. Implement Start, Stop, transcript
display, status/error feedback, and copy-to-clipboard.

### Phase 4 --- Language Intelligence

Improve automatic language detection and mixed Persian-English handling.
Tune chunk sizes and overlap, reduce duplicate/missing text at
boundaries, and add language-focused tests.

### Phase 5 --- Quality and Release

Expand automated tests, measure performance, improve resource cleanup,
add application packaging with PyInstaller, document installation/use,
and configure GitHub Actions checks.

## 10. Testing and Acceptance Criteria

### General

-   Unit tests shall not require a physical microphone or download a
    speech model.
-   Use mocks/fakes for audio devices and the recognition engine in
    automated tests.
-   Keep a small set of manual integration checks for real microphone
    and model behavior.
-   Do not make network-dependent tests part of the default test suite.

### Phase 1 acceptance

-   Project installs in a clean Python 3.12 virtual environment.
-   Audio capture and buffering components have testable interfaces.
-   Faster-Whisper integration can transcribe a supplied audio sample.
-   Persian and English sample transcription paths are verified manually
    or with optional integration tests.
-   Unit tests and Ruff checks pass.

### Phase 2 acceptance

-   A session can start, accept audio chunks, emit transcript updates,
    and stop cleanly.
-   Recognition runs outside the audio callback and does not block audio
    capture.
-   Queue behavior and shutdown are tested.
-   Errors are surfaced without leaving capture resources active.
-   Incremental output is demonstrated with a real microphone.

### Phase 3 acceptance

-   GUI remains responsive during model loading and transcription.
-   Start/Stop, transcript display, status/error messages, and copy
    work.
-   Persian and English text render correctly.

### Phase 4 acceptance

-   Automatic language detection is exercised on Persian and English
    samples.
-   Mixed-language limitations and behavior are documented.
-   Chunk-boundary duplication is evaluated and reduced where practical.

### Phase 5 acceptance

-   CI runs automated tests and Ruff checks.
-   Windows executable can be built from documented steps.
-   Installation and usage instructions are complete.

## 11. Repository and Engineering Workflow

-   Use a `src/` layout and keep tests under `tests/`.
-   Store project requirements and decisions in `docs/SRS.md` and update
    it when scope or behavior changes.
-   Maintain a useful `README.md`, `.gitignore`, and dependency
    configuration.
-   Use conventional, descriptive commit messages.
-   Work in meaningful milestones; do not split work into excessive
    micro-tasks.
-   Before every push, inspect the current branch, working tree, staged
    diff, and recent history.
-   Run relevant tests and quality checks before committing.
-   Commit each completed feature or coherent milestone and push it to
    GitHub.
-   Use feature branches and pull requests when work is substantial,
    independently reviewable, or benefits from isolation. Create the
    branch, push it, open a PR, and merge it only when repository
    permissions and project policy allow.
-   Never force-push, rewrite shared history, or overwrite unrelated
    user changes.
-   If authentication, permissions, conflicts, failing checks, or an
    unexpected remote state prevent a safe push/PR/merge, stop and
    report the exact blocker. Do not claim an action succeeded unless it
    is verified.
-   Keep changes within the current phase. Do not start later-phase
    features early.

## 12. Assumptions and Risks

-   The user has a working Python 3.12 environment.
-   The first target platform is Windows, while the code should remain
    reasonably portable.
-   The user will provide or approve access to a GitHub repository and
    authentication.
-   Faster-Whisper model downloads may require an initial internet
    connection; subsequent inference can run locally.
-   CPU-only systems may have higher latency than systems with supported
    GPU acceleration.
-   Very short chunks can reduce recognition quality; long chunks
    increase latency.
-   Mixed-language recognition is inherently less predictable than
    single-language recognition and requires practical evaluation.
