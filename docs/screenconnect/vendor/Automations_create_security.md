# Create a new security automation

> Source: https://docs.connectwise.com/ScreenConnect_Documentation/Get_started/Administration_page/Automations_page/Create_a_new_security_automation  
> Copied 2026-10-17 (ConnectWise documentation, for reference; the live page may have changed).

##  Create a new security automation

 ### Introduction

This page explains how to create a security automation, formerly referred to as a trigger, which are a set of rules that will "fire" an email or a web request after a security event happens.

### Default security automations

On the Automations page, there are six pre-built automations in the Security Automations section.

- Notify when a user account is locked
- Notify when a user enters an invalid one-time password
- Notify when a user enters an invalid password
- Notify when a user successfully changed their password
- Notify when a user successfully logs into this instance

To see exactly how these automations are constructed, see the default security automations reference section.

### Create a new security automation

#### 1. Open the Automations page

Navigate to **Administration page** > **Automations**.

#### 2. Click **Create Security Automation**

Add a new automation by clicking the **Create Automation **drop-down. Then select **Create Security Event Automation.**

#### 3. Name your automation

In the window, enter a name for your new automation in the **Name** field.

#### 4. Add the condition for this automation to the IF section

First, decide on the condition you'd like to use. Which security event will cause your automation to fire?

For some ideas, click **+ **to open a shortcut menu. This menu includes ready-made event filters. Click a filter to add it to the Event Filter text box.

You can also click Show Reference to read more information about security automations.

#### 5. Add an action in the THEN section

To complete your automation, add at least one action.

There are two types of actions available for security events: **Send Email **and **Perform Web Request**.

##### Send Email

An SMTP (email) action automatically sends an email when its event conditions are met. For each automation, you can specify the message's **To**, **From**, **Subject**, **HTML Body**, and **Body** contents.

**Note: **The use of SMTP actions does not require configuring advanced mail options, but messages will come from and go to the default addresses.

##### Perform Web Request

Automatically perform a web request when the automation's conditions are met. This can be used to automatically update another application with information based upon the event.

#### 6. Click **Save**

Click Save and the window closes. Your automation appears listed on the page and is automatically enabled. To disable your automation, click the toggle button in the **Enabled **column.

### Default security automations reference

In this section, you can see how the default security automations are defined. On the Automations page, click **Clone** next to one of these automation names to create a copy. From there, edit the Event Filter, Subject, or HTML Body fields to suit your organization.

##### Notify when a user account is locked

This automation sends an email when a user has been locked out of their account.

| Event Filter | Event.EventType = 'LoginAttempt' AND Event.OperationResult = 'LockedOut' |
|---|---|
| Action | Email |
| Subject |  |
| HTML Body | false |
| Body | {Event.UserName} has been locked out of their account. Details: User Name: {Event.UserName} User Source: {Event.UserSource} IP address: {Event.NetworkAddress} Time: {Event.Time} |

##### Notify when a user enters an invalid one-time password

If a user enters a wrong one-time password (used in two-factor authentication or multifactor authentication setups), the automation will send an email.

| Event Filter | Event.EventType = 'LoginAttempt' AND Event.OperationResult = 'OneTimePasswordInvalid' |
|---|---|
| Action | Email |
| Subject | {Event.UserName} entered an invalid one-time password for their ScreenConnect account |
| HTML Body | false |
| Body | {Event.UserName} has entered an invalid one-time password for their ScreenConnect account. Details: User Name: {Event.UserName} User Source: {Event.UserSource} IP address: {Event.NetworkAddress} Time: {Event.Time} |

##### Notify when a user enters an invalid password

If a user enters a wrong one-time password (used in two-factor authentication or multifactor authentication setups), the automation will send an email.

| Event Filter | Event.EventType = 'LoginAttempt' AND Event.OperationResult = 'PasswordInvalid' |
|---|---|
|  | Email |
| Subject | {Event.UserName} entered an invalid password for their ScreenConnect account |
| HTML Body | false |
| Body | {Event.UserName} has entered an invalid password for their ScreenConnect account. Details: User Name: {Event.UserName} User Source: {Event.UserSource} IP address: {Event.NetworkAddress} Time: {Event.Time} |

##### Notify when a user successfully changed their password

| Event Filter | Event.EventType = 'ChangePasswordAttempt' AND Event.OperationResult = 'Success' |
|---|---|
|  | Email |
| Subject | {Event.UserName} changed their password for their ScreenConnect account |
| HTML Body | false |
| Body | {Event.UserName} has successfully changed the password for their ScreenConnect account. Details: User Name: {Event.UserName} User Source: {Event.UserSource} IP address: {Event.NetworkAddress} Time: {Event.Time} |

##### Notify when a user successfully logs into this instance

| Event Filter | Event.EventType = 'LoginAttempt' AND Event.OperationResult = 'Success' |
|---|---|
|  | Email |
| Subject | {Event.UserName} successfully logged into their ScreenConnect account |
| HTML Body | false |
| Body | {Event.UserName} has successfully logged into their ScreenConnect account Details: User Name: {Event.UserName} User Source: {Event.UserSource} IP address: {Event.NetworkAddress} Time: {Event.Time} |

### What's next

Test your automations by performing the security event you selected. For example, if your security automation is supposed to fire an email when someone logs in with an incorrect password, try logging into your instance with a bad password. You should expect to see the email arrive in your inbox within a few minutes. If it doesn't, double-check your automation condition and test your mail settings.

-

