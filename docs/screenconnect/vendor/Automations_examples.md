# Example session automations

> Source: https://docs.connectwise.com/ScreenConnect_Documentation/Get_started/Administration_page/Automations_page/Example_session_automations  
> Copied 2026-10-17 (ConnectWise documentation, for reference; the live page may have changed).

##  Example session automations

 ### Introduction

This page lists examples for creating a new session automation. These examples are sorted by action type:

- Email
- Web request
- Session event

#### Email (SMTP) examples

In the following examples, an email notification is sent if the condition is met. To

##### Notify when a host connects to an access session

| **Name** | Notify when a technician connects to an access agent |
|---|---|
| **IF** |
| **Event Filter** | ``` Event.EventType = 'Connected' AND Connection.ProcessType = 'Host' AND Session.SessionType = 'Access' ``` |
| **THEN** |
| **Action** | Email Action |

##### Notify when the guest side of an access session disconnects or reconnects

| **Name** | Notify when an Access machine disconnects or reconnects |
|---|---|
| **IF** |
| **Event Filter** | ``` (Event.EventType = 'Disconnected' OR Event.EventType = 'Connected') AND Connection.ProcessType = 'Guest' AND Session.SessionType = 'Access' ``` |
| **THEN** |
| **Action** | Email Action |

##### Notify when an offline session reconnects

| **Name** | Notify when an offline session reconnected |
|---|---|
| **IF** |
| **Event Filter** | ``` Event.EventType = Event.EventType = 'Connected' AND Session.Name = 'SessionA' ``` |
| **THEN** |
| **Action** | Email Action |

##### Notify when guest sends message to unconnected session

| **Name** | Notify when guest sends message to unconnected session |
|---|---|
| **IF** |
| **Event Filter** | ``` Event.EventType = 'SentMessage' AND Connection.ProcessType = 'Guest' AND Session.HostConnectedCount = 0 ``` |
| **THEN** |
| **Action** | Email Action |

##### Notify when guest Login Attempt during X hours

| **Name** | Notify when guest Login Attempt occurs between 10-18 |
|---|---|
| **IF** |
| **Event Filter** | ``` Event.EventType = 'LoginAttempt' AND HOUR(Event.Time) BETWEEN 10 AND 18 ``` |
| **THEN** |
| **Action** | Email Action |

##### Add an Email in the THEN section

- After entering the event filter, click **Send Email**.

- Enter description of in the Subject field.

- (Optional) Select true to turn on the **HTML Body**.

- (Optional)  Next, enter text into the Body field.

#### Perform Web Request (HTTP) examples

##### HipChat

In this example, we'll push a chat message from a guest to your HipChat chat room when no host is connected.

##### AutoReply (with an extension)

This example is using a very basic extension to automatically respond to a guest whenever he or she sends a message to a session where no Host is connected. The AutoReply method that is being called in the extension appears as follows:

The Event Filter has to specify the conditions. For this example, it should only execute if the guest has sent a message when no host is connected. The syntax for the filter looks like:

```

Event.EventType = 'SentMessage' AND Connection.ProcessType = 'Guest' AND Session.HostConnectedCount = 0
```

The **POST** HTTP Method requires the web server's URI, web service port, and the extension's GUID. The GUID is the extension's folder name in the App_Extension subdirectory inside the ScreenConnect installation folder. The URL would look similar to:

```

http://[SERVER_URI]:[WEB_SERVER_PORT]/App_Extensions/[EXTENSION_GUID]/Service.ashx/AutoReply
```

An HTTP Automation calling an extension would look like:

#### Session Event examples

In the below example, a session event occurs if the condition is met.

##### Send chat to guest when they connect to a support session

| **Name** | Send chat message to guest when they connect to a support session |
|---|---|
| **IF** |
| **Event Filter** | ``` Event.EventType = 'Connected' AND Connection.ProcessType = 'guest' AND Session.SessionType = 'Support' ``` |
| **THEN** |
| **Action** | Session Event Action |

##### Add an Session Event in the THEN section

After entering the event filter, click **Add Session Event.**

In the **Event Type** drop-down menu, select **QueuedMessage**.

Optionally enter a **Host Name**.

Next, enter your chat message in the **Data** field.

The resulting message when guests connect to a support session will look like this:

### What's next

Visit our list of automation definitions page which contains a comprehensive list of the available objects and properties.

-

