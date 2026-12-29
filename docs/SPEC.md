PROJECT: JARVIS — Personal AI Assistant

Act as a senior software architect, AI engineer, computer vision engineer, and desktop application developer.

Build a fully functional, intelligent personal assistant inspired by JARVIS from Iron Man. This must be a real application capable of interacting with the physical environment, understanding voice commands, detecting movement, recognizing objects, controlling the computer, and carrying out useful tasks.

Do not build a basic chatbot or a static dashboard. Build an extensible AI assistant with independent modules that work together.

1. Overall vision

Create a personal AI assistant that can:

- See and understand its surroundings through a webcam.
- Hear and understand spoken commands.
- Speak naturally using text-to-speech.
- Detect and track movement in real time.
- Recognize objects, people, and gestures.
- Understand what is happening on the computer screen when explicitly enabled.
- Control Windows applications and perform computer tasks.
- Search for information and analyze it.
- Remember useful information and previous conversations.
- Execute multi-step tasks autonomously within permission boundaries.
- Communicate with the user through a futuristic JARVIS interface.
- Eventually connect to an Android companion application.

The assistant should feel like an actual personal AI system rather than a collection of disconnected tools.

2. Platform and architecture

Build a Windows-first desktop application with an integrated local web dashboard.

Preferred architecture:

Desktop application

- Python backend.
- PySide6 desktop shell or another appropriate lightweight Windows desktop framework.
- FastAPI for the local service layer.
- WebSocket communication for real-time updates.
- Windows integration for application control, system information, and notifications.

Frontend

- React + TypeScript.
- Modern responsive dashboard.
- Real-time camera and sensor information.
- Voice interaction interface.
- Conversation history.
- Settings and permissions.

Local storage

- SQLite for conversation history, settings, and structured memory.
- Local file storage for configuration and optional snapshots.
- No mandatory cloud backend.
- No mandatory account or subscription.

Keep the architecture modular so individual systems can be upgraded without rebuilding the entire application.

3. AI intelligence system

This is one of the most important parts of the project.

Create a multi-provider AI system with intelligent routing.

Primary AI providers

Google Gemini

- Gemini 3.5 Flash-Lite.
- Use for complex reasoning, understanding instructions, planning, and analyzing information.
- Configurable API key.
- Handle rate limits and errors gracefully.

Groq

- Groq API integration.
- Support configurable models.
- Use for fast responses, tool selection, and reasoning when appropriate.
- Allow changing models without changing application code.

Open-source and local AI

- Ollama integration.
- Support compatible locally installed models.
- Allow models to be selected in settings.
- Explore lightweight models that can run efficiently on ordinary Windows computers.

Intelligent AI routing

Do NOT send every request to Gemini or Groq.

Implement a local intelligence layer that determines how to handle requests.

Examples:

Request| Preferred processing
What time is it?| Local
Turn on a connected device| Local integration
Detect movement| Local computer vision
Recognize a hand gesture| Local computer vision
Open an application| Local
Basic calculations| Local
Simple reminders| Local
Summarize a complicated document| Gemini/Groq
Complex questions| Gemini/Groq
Multi-step planning| Local + cloud AI
Analyze a complicated scene| Local vision + optional cloud AI

Create an AI provider manager that:

- Selects the appropriate model.
- Tracks API usage.
- Handles rate limits.
- Implements retry logic and timeouts.
- Uses local alternatives when possible.
- Avoids unnecessary API requests.
- Supports switching providers.
- Never exposes API keys in frontend code.

Do not silently substitute an unavailable model. Verify model availability and make model identifiers configurable.

4. Computer vision and environmental awareness

This is a major feature. JARVIS should be capable of understanding its physical surroundings.

Camera integration

Allow the user to:

- Select an available webcam.
- Enable or disable camera monitoring.
- View a live camera feed.
- Adjust camera resolution and frame rate.
- Choose between continuous monitoring and on-demand vision.
- Configure motion detection sensitivity.

The camera must never activate secretly. Clearly indicate when it is active.

Movement detection

Implement real movement detection using OpenCV.

Features:

- Detect movement within the camera frame.
- Identify changes between frames.
- Track moving objects.
- Estimate direction of movement.
- Estimate movement speed where feasible.
- Identify when someone enters or leaves the monitored area.
- Detect prolonged inactivity.
- Configure detection zones.
- Ignore insignificant movement such as lighting changes when possible.

Object recognition

Explore:

- YOLO models.
- OpenCV.
- ONNX Runtime.
- Other efficient open-source computer vision models.

Recognize common objects, people, animals, and other supported categories.

JARVIS should be able to answer questions such as:

- What is moving?
- Is someone in the room?
- What objects are on my desk?
- Did something change in the room?
- Where is a particular object in the camera frame?

Do not claim to recognize a specific individual unless an explicitly configured recognition system supports that capability.

Hand and body tracking

Integrate MediaPipe or equivalent open-source technology.

Features:

- Hand landmark detection.
- Finger tracking.
- Hand gesture recognition.
- Basic body pose estimation.
- Head movement detection.
- Gesture-based commands.

Example gestures:

- Open palm: activate a configurable command.
- Thumbs up: confirm an action.
- Closed fist: pause or stop an interaction.
- Pointing: identify an object or screen region.

Gestures must be configurable and should not trigger sensitive actions without confirmation.

Environmental awareness

Create an event system that can combine information from multiple sensors.

Examples:

- Motion detected.
- Person detected.
- Object detected.
- Camera unavailable.
- Microphone activity.
- Computer became idle.
- Computer resumed from sleep.

JARVIS should be able to interpret these events and provide meaningful notifications instead of overwhelming the user.

5. Voice interaction

Create a natural voice interface.

Speech recognition

Explore:

- Faster-Whisper.
- Whisper.
- Windows speech recognition.
- Other efficient offline speech recognition options.

Requirements:

- Local speech recognition where possible.
- Configurable microphone.
- Adjustable sensitivity.
- Push-to-talk mode.
- Optional wake word.
- Background listening only when explicitly enabled.

Text-to-speech

Explore:

- Piper.
- Windows native speech.
- Other lightweight open-source TTS systems.

Requirements:

- Natural-sounding voice.
- Configurable speaking speed.
- Adjustable volume.
- Interruptible speech.
- Ability to speak notifications and responses.

Example interaction:

User: "JARVIS, what's happening in the room?"

JARVIS: "There is movement near your desk. I can see a person entering the camera frame."

The assistant should communicate naturally, not sound like a robotic command-line program.

6. Computer control and automation

JARVIS should be capable of interacting with Windows.

Explore:

- Windows UI Automation.
- pywinauto.
- Playwright for browser automation.
- Windows APIs.
- PowerShell for approved system operations.

Capabilities:

- Open and close applications.
- Search files.
- Find documents.
- Organize files.
- Read selected documents.
- Open websites.
- Navigate websites.
- Interact with supported applications.
- Type text.
- Manage windows.
- Read system information.
- Launch scripts.
- Execute multi-step workflows.

Example:

User: "JARVIS, open my development environment and find my most recently modified project."

JARVIS should understand the request, locate the project, and carry out the task.

Permission system

Autonomy must have boundaries.

Allow routine, reversible actions to execute automatically when authorized.

Require explicit approval before:

- Sending emails or messages.
- Making purchases.
- Uploading files.
- Deleting files.
- Installing software.
- Changing security settings.
- Publishing or deploying projects.
- Accessing credentials.
- Performing irreversible operations.

Include:

- Confirmation dialogs.
- Activity history.
- Action cancellation.
- Emergency stop button.
- Configurable permission levels.

Never allow AI-generated instructions or external website content to bypass these permission controls.

7. Personal memory

Build a local memory system.

It should remember:

- Previous conversations.
- User-defined preferences.
- Important notes.
- Ongoing projects.
- Frequently used applications.
- Previously completed tasks.
- User-approved contextual information.

Implement:

- Searchable memory.
- Memory editing and deletion.
- Conversation history.
- Memory summaries.
- Optional automatic memory extraction.
- Ability to disable memory.

Keep private information on the computer unless the user explicitly authorizes sending it to an external AI provider.

8. Futuristic JARVIS interface

The interface should be inspired by the sophisticated holographic computer systems in Iron Man.

Do not make it look like a generic chatbot or ordinary administration dashboard.

Design direction:

- Dark charcoal and black background.
- Subtle blue, cyan, and silver accents.
- Futuristic typography.
- Circular visualization elements.
- Animated audio waveform.
- Animated central assistant visualization.
- Clean technical panels.
- Subtle transitions.
- Real-time status indicators.
- Minimal clutter.

Main dashboard

Include:

1. Central JARVIS visualization.
2. Voice activation control.
3. Live conversation panel.
4. Camera monitoring panel.
5. Movement detection status.
6. Computer system status.
7. Active tasks.
8. AI provider and model status.
9. Recent environmental events.
10. Notification area.

Additional pages

Environment

- Camera feed.
- Motion detection.
- Object detection.
- Hand tracking.
- Detection history.
- Camera configuration.

Computer

- Running applications.
- System information.
- Available automation tools.
- Task execution history.

Memory

- Conversations.
- Saved memories.
- Notes.
- Search.

AI Settings

- Gemini configuration.
- Groq configuration.
- Ollama configuration.
- Model selection.
- API usage.
- Routing preferences.

Automation

- Create workflows.
- View active workflows.
- Configure permissions.
- Review completed actions.

Settings

- Audio devices.
- Camera devices.
- Appearance.
- Startup behavior.
- Resource usage.
- Privacy.
- Notifications.

The interface must work at different window sizes and should support a full-screen mode.

9. Computer resource management

This is extremely important.

The application must not unnecessarily drain battery, overheat the computer, or consume resources when idle.

Implement a resource management system.

Requirements:

- Configurable CPU usage limits.
- Adjustable camera frame rates.
- Adjustable vision resolution.
- Pause expensive computer vision when idle.
- Pause unnecessary background processing.
- Avoid unnecessary polling.
- Use asynchronous processing.
- Use GPU acceleration when available.
- Avoid requiring a dedicated GPU.
- Allow individual modules to be disabled.
- Monitor CPU and memory consumption.
- Provide a resource usage dashboard.

Sleep and laptop lid behavior

The application must respect Windows power settings.

- Do not continuously prevent Windows from sleeping.
- Detect system suspend and resume.
- Gracefully pause services before sleep.
- Restore necessary services after waking.
- Do not assume the webcam or microphone remains accessible when the laptop lid is closed.
- Allow the user to configure whether the assistant should operate while the computer is awake and idle.
- Never keep the display on unnecessarily.
- Provide a low-resource background mode.

If the user closes the laptop lid and Windows suspends the computer, the assistant should safely pause rather than attempting to operate.

10. Notifications and proactive behavior

JARVIS should be proactive without becoming annoying.

Examples:

- Notify when movement is detected.
- Notify when an important task completes.
- Alert when a configured system condition occurs.
- Remind the user about scheduled tasks.
- Report errors.
- Provide optional spoken notifications.

Create configurable notification categories and quiet hours.

Never constantly announce ordinary environmental changes unless configured to do so.

11. Security and privacy

Security must be considered throughout development.

Requirements:

- Local-first processing.
- Encrypted storage for sensitive configuration.
- Secure API key storage.
- No hardcoded API keys.
- No public exposure of local control endpoints.
- Authentication for remote access.
- Explicit camera and microphone permissions.
- Visible monitoring indicators.
- User-controlled data retention.
- No automatic uploading of camera footage.
- No hidden recording.
- No unrestricted execution of AI-generated shell commands.

12. Future Android integration

Architect the project so an Android companion app can be developed later.

Potential functionality:

- Talk to JARVIS remotely.
- Send commands.
- Receive notifications.
- View assistant status.
- Approve or reject actions.
- View selected camera events.
- Access approved memories.
- Trigger computer automation.

Use a secure API and authenticated device pairing.

Do not require the Android application for the initial Windows release.

13. Development requirements

Build the project in logical phases.

Phase 1 — Foundation

- Create the project structure.
- Build the desktop application.
- Build the web dashboard.
- Implement local communication.
- Implement settings and persistent storage.

Phase 2 — AI

- Implement the AI provider manager.
- Integrate Gemini.
- Integrate Groq.
- Integrate Ollama.
- Build intelligent routing.
- Implement conversation history.

Phase 3 — Voice

- Microphone integration.
- Speech recognition.
- Text-to-speech.
- Voice conversations.
- Optional wake word.

Phase 4 — Vision

- Webcam integration.
- Motion detection.
- Object recognition.
- Hand tracking.
- Event detection.

Phase 5 — Computer automation

- Windows application control.
- Browser automation.
- File operations.
- Permission engine.
- Multi-step task execution.

Phase 6 — Memory and autonomy

- Persistent memory.
- Contextual understanding.
- Task planning.
- Proactive notifications.
- Activity history.

Phase 7 — Optimization

- CPU and memory optimization.
- Idle behavior.
- Sleep and resume handling.
- Startup behavior.
- Error recovery.

Phase 8 — Final polish

- Refine the JARVIS interface.
- Test every feature.
- Fix bugs.
- Document installation and configuration.
- Prepare a distributable Windows application.

14. Important implementation rules

1. Build actual working features, not buttons that do nothing.
2. Do not create fake camera feeds or simulated AI responses.
3. Do not substitute placeholder data for real sensor information.
4. Do not implement everything inside one giant Python file.
5. Separate vision, audio, AI, automation, memory, and interface modules.
6. Handle errors without crashing the entire application.
7. Make modules independently testable.
8. Do not expose API keys to the browser.
9. Provide clear installation instructions.
10. Make the application usable without a paid AI API.
11. Allow individual AI providers to be disabled.
12. Keep local functionality available when internet access is unavailable.
13. Provide sensible defaults rather than requiring extensive configuration.
14. Do not sacrifice security for convenience.

15. Definition of completion

The application should ultimately demonstrate the following:

- I can speak to JARVIS and receive spoken responses.
- JARVIS can use Gemini, Groq, and local models.
- JARVIS can intelligently decide which AI provider to use.
- JARVIS can see through my webcam when enabled.
- JARVIS can detect and track movement.
- JARVIS can recognize supported objects.
- JARVIS can recognize configured hand gestures.
- JARVIS can understand basic environmental events.
- JARVIS can control Windows applications.
- JARVIS can execute approved multi-step tasks.
- JARVIS can remember information locally.
- JARVIS can notify me about important events.
- JARVIS can operate with low resource consumption when idle.
- JARVIS can recover properly after Windows sleeps or restarts.

Final instruction:

Start by examining the development environment and creating the complete project architecture. Then implement the application phase by phase.

Prioritize a reliable, functional foundation over trying to build every advanced feature immediately.

Do not stop after creating the UI. Continue implementing the backend, integrations, and actual functionality. Test each major feature before moving to the next phase.

Maintain a clear development checklist, document completed functionality, and report any feature that cannot yet be implemented rather than pretending it works.

The long-term goal is to create a genuinely useful personal AI assistant that feels as close as realistically possible to JARVIS from Iron Man.
