# Session events

> Source: https://docs.connectwise.com/ScreenConnect_Documentation/Developers/Session_events  
> Copied 2026-10-17 (ConnectWise documentation, for reference; the live page may have changed).

##  Session events

 ### Introduction

This page lists and describes session events that can occur during a ScreenConnect session. You will see these events referenced in places like a session's timeline, in audit logs, and in a database maintenance plan.

**Note:** The session event **EndedSession **was renamed to **DeletedSession** in version 2021.4.

### Session events

| **Event type** | **Example actions that caused the event** |
|---|---|
| AcknowledgedEvent | Viewing a notification such a chat message or an elevation request |
| AddedNote | Adding a note to a session |
| AnnotatedEvent | Used to attach additional information to events, e.g. how Access Management attaches VirusTotal information to EncounteredElevationPrompt events |
| ApprovedRequest | The user's request, such as RequestedElevation or RequestedAdministrativeLogon, was approved. Used for ConnectWise Access Management. |
| CanceledRequest | The user's request, such as RequestedElevation or RequestedAdministrativeLogon, was canceled. Used for ConnectWise Access Management. |
| Connected | A guest, host, or remote machine connecting to the server |
| CopiedFiles | Transferring a file from a session using copy and paste |
| CopiedText | Currently not in use |
| CreatedSession | Creating a new session |
| DeletedEvent | Marks the correlated event as deleted by the use SentMessage, QueuedCommand, etc. |
| DeletedSession | Deleting a session, removing it from the Host page. This event was previously named **EndedSession**. |
| DeniedRequest | The user's request, such as RequestedElevation or RequestedAdministrativeLogon, was denied. Used for ConnectWise Access Management. |
| Disconnected | A guest, host, or remote machine disconnecting from the server |
| DraggedFiles | Transferring a file from a session using drag-and-drop |
| EncounteredElevationPrompt | An end user encountered a Windows UAC elevation prompt. |
| EncounteredLogonScreen | The administrative logon is appearing on the login screen. Used for ConnectWise Access Management. |
| EndedCapture | Occurs when video recording has ended. In the Detail column for this event, there are two fields: - **Data:** Contains the length of the video in bytes (pre-compression) - **Capture:** A link to download the transcoded video (AVI) |
| InitiatedJoin | A guest attempting to join the session |
| InvitedGuest | Sending an email invitation to a guest |
| ModifiedCode | Editing the session join code for a support or meeting session |
| ModifiedCustomProperty | Editing a session’s custom property field |
| ModifiedGuestInfo | Fires when a guest client reports new guest info. This event is not persisted to the database. |
| ModifiedHost | Transferring a session to another host |
| ModifiedIsPublic | Changing whether the session is publicly displayed on the Guest page |
| ModifiedName | Editing the name of a session |
| QueuedCommand | Sending a command to a remote machine |
| QueuedElevatedTool | Running a tool with elevated privileges |
| QueuedForceDisconnect | Disconnecting a host or a guest from a session |
| QueuedGuestInfoUpdate | Clicking **Update Guest Info** to refresh a session screenshot and machine information |
| QueuedInstallAccess | Turning a support session into an access session |
| QueuedInvalidateLicense | Session Manager checking if an active session is valid according to licensing terms |
| QueuedLogonSessionLock | Lock a guest machine when the host disconnects |
| QueuedLogonSessionLogoff | Logoff a user when the host disconnects |
| QueuedMessage | Sending a chat message to a machine that is offline |
| QueuedProceedAdministrativeLogon | For Access Management. Automatically logging in with an ephemeral administrator account. |
| QueuedProceedElevation | For Access Management. Automatically elevating a user past UAC prompts. |
| QueuedReinstall | Reinstalling or upgrading an access agent from the Host page |
| QueuedTool | Running a tool from the toolbox |
| QueuedUninstall | Uninstalling an access agent from the Host page |
| QueuedUninstallAndDelete | Uninstalling an access agent and deleting the session |
| QueuedWake | Issuing a wake-on-LAN command to an access agent |
| RanAutoReinstall | Run an auto reinstall on a machine |
| RanCommand | Receiving output from running a command from the Host page |
| RanFiles | Run a file on a remote session |
| ReceivedPrintJob | Receiving a print job from a remote machine using remote printing |
| RequestedAdministrativeLogon | A user requested a temporary administrative logon. Used for ScreenConnect Privileged Access. |
| RequestedElevation | An end user requested the elevation of a Windows UAC elevation prompt. Used for ScreenConnect Privileged Access. |
| RequestTimedOut | The elevation request from UAC expired before a technician was able to address it. Used for ScreenConnect Privileged Access |
| ResetRegisteredGuestClient | Used by the Reset Registered Guests extension |
| SentFiles | Sending a file via the host client |
| SentMessage | Sending a chat message |
| SentPrintJob | Sending a print job to a printer using remote printing |
| StartedCapture | Occurs when video recording started for a remote session. |
| SwitchedLogonSession | Switching to a different logon session or switching to Backstage |

### Event attributes

Events can also have the following attributes:

| **Attribute** | **Description** |
|---|---|
| UserDeleted | The event was deleted by the user, such as deleting a note |
| NeedsProcessing | The event needs to be evaluated by the relay for action |
| NeedsAcknowledgement | The event will have a little notification dot on the Host page, like chat notifications |

### Deprecated events

Prior to version 6.0, some events had two states: Queued and Processed. While there is some backwards compatibility, we do not recommend referencing these events in extensions or automations.

| ProcessedCommand |
|---|
| ProcessedForceDisconnect |
| ProcessedGuestInfoUpdate |
| ProcessedInvalidateLicense |
| ProcessedMessage |
| ProcessedReinstall |
| ProcessedTool |
| ProcessedUninstall |
| ProcessedWake |

-

