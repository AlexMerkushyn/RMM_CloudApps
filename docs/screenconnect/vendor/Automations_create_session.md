# Create a new session automation

> Source: https://docs.connectwise.com/ScreenConnect_Documentation/Get_started/Administration_page/Automations_page/Create_a_new_session_automation  
> Copied 2026-10-17 (ConnectWise documentation, for reference; the live page may have changed).

##  Create a new session automation

 ### Introduction

This page explains how to create a session automation, formerly referred to as a trigger, which are a set of rules that "fire" after a condition is met.

### How an automation works

An automation follows the "if/then" model: if a condition happens then execute this action.

For example,

- If a machine is offline, send an email to a technician when the machine comes back online
- If a technician creates or joins a session, send an email to a user
- If a user joins a support session, send a welcoming chat message

### Create a new session automation

#### 1. Open the Automations page

Navigate to **Administration page** > **Automations**.

#### 2. Click **Create Automation**

Add a new automation by clicking the **Create Automation **drop-down. The select **Create Session Event Automation.**

#### 3. Name your automation

In the window, enter a name for your new automation in the **Name** field.

#### 4. Add the condition for this automation to the IF section

First, decide on the condition you'd like to use. What event will cause your automation to fire?

Events occur all of the time within ScreenConnect; they can include a user sending a message, a computer losing connection, or reinstalling an access agent. Browse our list of events and select at least one for your automation.

When you've decided on the events to use for your automation, you'll enter them in the **Event Filter** text box. You'll need to do this in a specific format: In the example below, we've selected the event type **SentMessage**.

Here's how we'll enter it in the Event Filter text box.

```

Event.EventType = 'SentMessage'
```

You can also click **+ **to open a shortcut menu. This menu includes ready-made event filters. Click a filter to add it to the Event Filter text box.

You can expand your event filter with more detail such as:

- Who or when the event was automated by
- Information about the connection
- Session-specific information such as the event's name, number of connected hosts, etc.

For example, here is an automation that executes whenever a host named Ralph attempts to reinstall a Windows access agent:

```

Event.EventType = 'QueuedReinstall' AND Event.Host = 'Ralph' AND (Session.GuestOperatingSystemName LIKE '*' + 'Windows' + '*')
```

##### Try it out!

Try playing with the tool below to see how event filters are constructed.

If a...
 guesthost

is...
 connecteddisconnected

to...
 an access sessiona support session

...and...
 the guest system memory available (MB)last disconnected event time  =><

 Your event filter is:

#### 5. Add an action in the THEN section

Actions are executed when certain events occur, and multiple actions can be executed based upon the same event filter. To complete your automation, add at least one action.

There are three types of actions: **Send Email**, **Perform Web Request**, and **Add Session Event.**

##### Send Email

An SMTP (email) action automatically sends an email when its event conditions are met. For each automation, you can specify the message's **To**, **From**, **Subject**, **HTML Body**, and **Body** contents.

**Note: **The use of SMTP actions does not require configuring advanced mail options, but messages will come from and go to the default addresses.

##### Perform Web Request

Automatically perform an HTTP method when its conditions are met. This can be used to automatically update another application with information based upon the event.

##### Add Session Event

With this action, you can create a session event when a condition is met. See our list of session events to see what kinds of events you can create.

**Note**: You can add multi-line input in the **Data** field, such as a script.

#### 6. Click **Save**

Click Save and the window closes. Your automation appears listed on the page and is automatically enabled. To disable your automation, click the toggle button in the **Enabled **column.

### What's next

- See our example session automations for ideas and tips.
- Visit our list of automation definitions page which contains a comprehensive list of the available objects and properties.

-

