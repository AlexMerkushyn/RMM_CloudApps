# Security page

> Source: https://docs.connectwise.com/ScreenConnect_Documentation/Get_started/Administration_page/Security_page  
> Copied 2026-10-17 (ConnectWise documentation, for reference; the live page may have changed).

##  Security page

 ### Introduction

On the Security page, you can create user accounts and edit their permissions for users of ScreenConnect™.

The page is divided into three sections: User Sources, Roles, and Revoke Access.

**Note**: The Security page and it's feature set is not included with the ScreenConnect™ Free license.

**Tip:** When you edit a setting, the Security page will automatically save your changes.

### User Sources

There are six choices for handling user accounts: Internal, Windows Active Directory, LDAP, SAML, OpenID Connect and OAuth2. For more information, see our user sources documentation.

### Roles

Administrators can create roles, and each role contains a set of permissions. See our page on defining user roles and permissions to learn more about creating and managing roles and users.

### Revoke user access

On the Security page, there is a **Revoke Access** section with these options:

- Host Passes – Force all host passes to expire
- Host Session Connections – Force all technicians to disconnect from their sessions
- Authentication Sessions – Force all technicians to log out of the instance. Also resets the "Trust this Device" checkbox when logging into the instance.

#### Force all host passes to expire

Host passes expire after a certain amount of time, but you can force them to expire immediately.

##### 1. Open the **Administration > Security page**

##### 2. Under **Revoke Access**, find **Host Passes**

##### 3. Click **Revoke**

##### 4. Click **Revoke All Host Passes**

#### Force all technicians to disconnect from their sessions

With this option, all connected hosts will be forcibly disconnected from any remote device.

##### 1. Open the **Administration >  Security page**

##### 2. Under **Revoke Access**, find **Host Session Connections**

##### 3. Click **Revoke**

##### 4. Click **Revoke All Host Session Connections**

#### Force all technicians to log out of the instance

You can force all technicians to sign out of the web interface. This will also reset the "Trust this device" checkbox; even if a technician has selected that checkbox, they will still need to log into your instance again.

##### 1. Open the **Administration > Security page**

##### 2. Under **Revoke Access**, find **Authentication Sessions**

##### 3. Click **Revoke**

##### 4. Click **Revoke All Authentication Sessions**

### What's Next

Learn more about defining user roles and permissions.

-

