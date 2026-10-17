# Audit page

> Source: https://docs.connectwise.com/ScreenConnect_Documentation/Get_started/Administration_page/Audit_page  
> Copied 2026-10-17 (ConnectWise documentation, for reference; the live page may have changed).

##  Audit page

 View a log of events, connections, and videos (if enabled) of your sessions.

### Introduction

The Audit page allows an administrator to view session activity, such as host and guest connections, during a specific time and date range. There are two types of auditing: basic and extended.

**Note:** Check your database maintenance plan to see how often data and extended auditing videos are deleted.

#### Basic auditing

A basic auditing query will generate a report on all sessions from a specified time range.

##### Query Audit Log

The Query audit log button allows you to run the query for the time range, session name, or filters you have selected.

##### Query Audit Log to CSV

The Query audit log button allows you to run the query for the time range, session name, or filters you have selected and downloads it as a .csv file with all that information onto your device.

#### Extended auditing

An extended auditing query will return the same information as a basic auditing query. You can also include a link to download session video recordings if you opt to **Include Session Captures**. These recordings are stored on the ScreenConnect server.

When extended auditing has been enabled, you can download a recording by clicking the **Download Video** link for a particular session in StartedCapture and EndedCapture events.

**Note: **Extended auditing is available for select cloud packages.

### Filter an audit log by session name

In both Basic and Extended Auditing, you can view connections and events for a single session by typing in the **Session Name** field.

### Filter audit log by session event

In both Basic and Extended Auditing, you can select a specific event to view in the audit log. As you're building your audit request, select from the **Session Event Type** drop-down menu.

**Tip:** See our session events reference for descriptions of each session event.

### Filter audit log by security event

In both Basic and Extended Auditing, you can select a specific security event to view in the audit log. As you're building your audit request, select from the **Security Event Type** drop-down menu.

#### Logging in, logging out, and changing passwords

The events are:

- LoginAttempt
- LogoutAttempt
- ChangePasswordAttempt
- ResetPasswordAttempt

The results of these events can include:

- Success
- ChangeablePasswordExpired
- UnchangeablePasswordExpired
- OneTimePasswordRequired
- OneTimePasswordInvalid
- OneTimePasswordProviderInvalid
- OneTimePasswordUserKeyInvalid
- UserNameInvalid
- PasswordInvalid
- LockedOut

#### User Source Changes

When a user makes any change to the User Sources present on the Security page, the action is recorded in the audit log. These actions to user sources are now logged:

- UserSourceAdded
- UserSourceConfigurationChanged
- UserSourceRemoved
- UserSourceDisabled
- UserSourceEnabled
- UserCreated

Each of these logged events includes this information:

- **User Name:** The user who made the change
- **Result:** Whether the action was successful
- **Address:** The IP address of the administrator who performed the action
- **User Agent:** Browser and device information of the administrator who made the change
- **URL Referrer:** The page where the change was made, usually the Security page

#### Revoke access security events

When an administrator revokes access to host passes, host session connections, and authentication sessions, a security event is recorded in the audit log: **RemoveAccessUsed** .

Each RemoveAccessUsed event includes this information:

- **Token Type: **The type of authentication token that was revoked. This can be:
  - **DelegatedAccessTokens:** Used for host passes
  - **AuthenticationSessions:** Used for users logged into the ScreenConnect web interface
  - **PrimaryAccessTokens:** Used for connecting to remote sessions

- **User Name:** The administrator who performed the "revoke" action
- **Result: **Whether the action was successful
- **Address:** The IP address of the administrator who performed the action
- **User Agent:** Browser and device information of the administrator who performed the action
- **URL Referrer:** The page where the revoke action was taken, usually the Security page

#### Automation Changes

When an administrator makes changes to the Automations (formerly known as Triggers) on the Automations page, the action is recorded in the audit log. These actions to automations are now logged.

TriggerCreated

- **New Trigger Name: **The name of the new automation
- **User Name: **The administrator who created the trigger
- **Result: **The result of the operation
- **Address: **The IP address of the administrator who performed the action
- **User Agent: **Browser and device information of the administrator who performed the action
- **URL Referrer: **The page where the automation action was taken

TriggerEdited

- **Original Trigger Name: **The original name of the automation
- **New Trigger Name: **The new name of the automation
- **User Name: **The administrator who created the trigger
- **Result: **The result of the operation
- **Address: **The IP address of the administrator who performed the action
- **User Agent: **Browser and device information of the administrator who performed the action
- **URL Referrer: **The page where the automation action was taken

TriggerDeleted

- **Trigger Name: **The name of the automation
- **User Name: **The administrator who created the trigger
- **Result: **The result of the operation
- **Address: **The IP address of the administrator who performed the action
- **User Agent: **Browser and device information of the administrator who performed the action
- **URL Referrer: **The page where the automation action was taken

TriggerStatusChanged

- **Trigger Name: **The name of the automation
- **Action: **The new state of the automation: enabled or disabled
- **User Name: **The administrator who created the trigger
- **Result: **The result of the operation
- **Address: **The IP address of the administrator who performed the action
- **User Agent: **Browser and device information of the administrator who performed the action
- **URL Referrer: **The page where the automation action was taken

-

