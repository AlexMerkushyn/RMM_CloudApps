# Integration guide

> Source: https://docs.connectwise.com/ScreenConnect_Documentation/Developers/Integration_guide  
> Copied 2026-10-17 (ConnectWise documentation, for reference; the live page may have changed).

##  Integration guide

 ### Introduction

This article will describe a basic approach on how to integrate with ScreenConnect™.

**Note: **With the introduction of extensions, creating and maintaining integrations is significantly easier than in previous versions.

#### Client Information

The **public key thumbprint** can be used to identify a remote access agent to a specific ScreenConnect server after it has been installed. This 16-character long string appears in a few places on the client side, but the easiest location to find it is in the client's installation folder (C:\Program Files (x86)\ScreenConnect Client (xxxxxxxxxxxxxxxx) on Windows and `/opt/connectwisecontrol-xxxxxxxxxxxxxxxx` on Mac and Linux, the x's denote the thumbprint).

Alternatively, the public key can be retrieved by using a service to make an API call against the ServerCryptoManager similar to:

```

public string GetServerPublicKeyThumbprint()
{
	return ServerCryptoManager.Instance.PublicKeyFingerprint;
}

```

##### Client Launch Parameters

For every session launched, there is an object which contains a set of information used to initialize it. This information is referred to as the **Client Launch Parameters.** These parameters are passed back to the server when the session is created so they need to be URL-encoded.

On Windows clients, the launch parameters are located in the registry at:

- `HKEY_LOCAL_MACHINE\SYSTEM\CurrentControlSet\Services\ScreenConnect Client (xxxxxxxxxxxxxxxx)\ImagePath`

On Linux and Mac clients, it's found in the ClientLaunchParameters.txt file in the client installation folder:

- `/opt/screenconnect-xxxxxxxxxxxxxxxx/ClientLaunchParameters.txt`

A brief overview of the launch information for an access session follows:

| **Name** | **Variable** | **Description** | **Example (if applicable)** |
|---|---|---|---|
| SessionType | e | The type of session (Support, Meet, or Access) | e=Access |
| ProcessType | y | The session's participant type (Guest or Host) | y=Guest |
| Host | h | The URI used to reach the server's relay service | h=live.screenconnect.com |
| Port | p | The port on which the relay service operates | p=8041 |
| SessionID | s | The GUID used to identify the client to the server | s=0030556d-f0ba-4a19-94d1-a6df242a4a41 |
| EncryptionKey | k | The encryption key used to verify the server's identity | k= |
| SessionName | i | The name of the session as it appears on the Host page | i=DC_Server01 |
| CustomProperties | c | The value of any pre-defined custom properties | c=Server&c=CompanyB&c=&c=&c=&c=&c=&c= |
| NameCallbackFormat | t | The value the client tells the server is the name of the session | t= |

### Security

There are a number of ways to secure any extension you make against unwanted method calls. Since ScreenConnect does not expose authenticating as a public HTTP interface, you would have to include functionality in your extension to handle it.

#### API Interface Token

The easiest would be to use something similar to an API token that you generate for the extension. The easiest way would be to just use a Guid, which can be generated quickly and easily on various sites on the internet. You can manage this token in a few ways including hard coding it into the methods or utilizing extension settings to maintain the value.

If you choose to hard-code the token, you can verify it's presence by passing it in the method's arguments and running a comparison:

```

if(integrationKey != "the correct value")
	return;

```

#### Specifying Allowed Domains

You can also specify domains from which calls to the API are allowed to come. The following example uses the Extension setting AllowedOrigin specified in the Manifest.xml file to control which domains are allowed to make calls:

```

protected override bool ShouldAllowOrigin(string originString)
{
	return base.ShouldAllowOrigin(originString) || Regex.IsMatch(originString, "https?://([^/]+\\.)?" +
Regex.Escape(ExtensionContext.Current.GetSettingValue("AllowedOrigin")) + "(:\\d+)?(/.*)?");
}

```

The statement uses the standard C# regex syntax.

### Integration examples

#### Create a support session

Say you have a ticket or CRM-type system and you want to quickly create a support session. First, you will have to create an extension to handle the call and pass the information to the Session Manager. An example session method to create a session follows:

```

public Guid CreateSession(string name)
{
	var session = SessionManagerPool.Demux.CreateSession(SessionType.Support, name, null, false, name);

	return session.SafeNav(s => s.SessionID);
}

```

This method takes the session's name, creates a Support session, and returns the Session's ID as a GUID.

#### Find or create a session

The following Extension method will return the GUID of a session if it already exists and, if it does not exist, it will create and return the GUID of the newly created session.

```

public Guid FindOrCreateSession(string name, string host)
{
	var session = SessionManagerPool.Demux.GetSessions().FirstOrDefault(s => s.Name == name);

	if (session == null)
		session = SessionManagerPool.Demux.CreateSession(SessionType.Support, name, host, false, name);

	return session.SafeNav(s => s.SessionID);
}
```

-

