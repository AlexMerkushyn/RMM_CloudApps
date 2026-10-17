# Report Manager

> Source: https://docs.connectwise.com/ScreenConnect_Documentation/Supported_extensions/Administration/Report_Manager  
> Copied 2026-10-17 (ConnectWise documentation, for reference; the live page may have changed).

##  Report Manager

 | **Report Manager** |
| Author(s) | ConnectWiseConnectWise Labs |
|---|---|
| Latest version | 1.8.19 |
| Required server version | 5.5+ |

### Introduction

The Report Manager extension is a powerful tool for constructing queries and generating reports based on different ScreenConnect™ session activities. This extension utilizes the ScreenConnect Reporting API introduced in version 5.5.

This document will provide an overview of the terminology, background information, and the architecture of the Report Manager. View our page on creating a new report to get started with building your own reports, or review our existing example reports.

### Install the extension

To install an extension, follow these steps.

- Navigate to your **Administration **> **Extensions**.
- Click **Browse Extension Marketplace** to view the list of available extensions.
- Search for the extension.
- Click on the extension, then click **Install**.

After it's installed, you'll see it listed on your Extensions page.

### Launch the Report Manager

From the Administration page, click the **Extras Menu** and select **Report Manager**.

**Note:** Depending on your theme, you might see this icon in the upper right-hand corner.

### How it works

The Report Manager can generate two main categories of reports: **reports based on properties** and **reports based on events**.

- Reports based on properties will retrieve descriptive information about a session or session connection, such as a session’s ID, a host’s name, and a session type.
- Reports based on events will return items that have occurred within the context of a session or session connection. Examples of events include processing a reinstallation, whether a session name has been modified, sending a print job, and running a command.

### Types of reports

The Report Manager extension can create four different types of reports: Session, SessionConnection, SessionEvent, and SecurityEvent.

#### Session

A Session report type will generate reports about session properties including:

- SessionID
- SessionType
- NameLength
- Guest last activity time
- Guest operating system name

#### SessionConnection

A SessionConnection report type will create a report based on session connection properties, including:

- Time of connection
- Time of disconnection
- Connection duration
- Version of the client
- Network address

#### SessionEvent

A SessionEvent report type will generate reports on session events that occur outside of an active host or guest connection. SessionEvent reports will retrieve information on actions performed on sessions via the Host page such as:

- CreatedSession
- EndedSession
- ProcessedReinstall
- AddedNote

#### SecurityEvent

A SecurityEvent report type will create a report based on session security events, including:

- Login attempt
- Logout attempt
- Change password attempt
- Reset password attempt

### Aggregation type: ungrouped or grouped

When you create or edit a report, you will need to specify which aggregation type should be used to format your output: ungrouped or grouped.

Reports with an **ungrouped** aggregate type will output rows with "select fields" of your choice as columns. You can add an optional filter to refine your results.

Reports with a **grouped** aggregate type will combine like rows to generate a summary report. You can add optional items such as a filter for your summarized rows, "select fields," and an "aggregate" filter to further refine your select fields.
  Example Ungrouped "SessionConnectionEvent" report
| **S essionName** | **ParticipantName** |
|---|---|
| Test Meeting | Administrator |
| VIENNA | Administrator |
| VUTIL | Administrator |
| VUTIL | Administrator |
| VUTIL | Administrator |
| VUTIL | Administrator |
| VUTIL | Administrator |
| VUTIL | Administrator |
| VUTIL | Administrator |
| vbuntu14 | Administrator |
| vbuntu14 | Administrator |
| vbuntu14 | Administrator |
| vbuntu14 | Administrator |

Example Grouped "SessionConnectionEvent" report

| **SessionName** | **ParticipantName** | **Count** |
|---|---|---|
| Test Meeting | Administrator | 1 |
| VIENNA | Administrator | 1 |
| VUTIL | Administrator | 7 |
| vbuntu14 | Administrator | 4 |

### View all available fields

You can view a list of all available fields by generating a meta report. To generate a meta report, append "/Report.csv" at the end of your ScreenConnect site's URL. You can also generate the meta report as an XML or JSON file.

Examples:

- http://myscreenconnectsite.com/Report.csv
- http://myscreenconnectsite.com/Report.xml
- http://myscreenconnectsite.com/Report.json

### Extension settings

To configure the extension, from the Extensions page, click the Options menu. Select Edit Settings to open the Edit Extension Settings dialog.

| **Key** | **Description** | **Default Value** |
|---|---|---|
| SavedReports | Saved report names and query definitions |  |
| ReportEmailDefaultToAddress | Default email address used to populate email report input |  |
| ReportEmailSubject | Email subject line to use for emailing reports | ScreenConnect Report: {0} |
| ReportEmailBodySalutation | Salutation used in the body of report emails | Greetings |
| ReportEmailBodyMessage1 | Line one of the message included in the body of report emails | A CSV-formatted copy of the report entitled '{0}' has been attached to this email. |
| ReportEmailBodyMessage2 | Line two of the message included in the body of report emails | The report may be subsequently executed via the following link: {0}. |
| ReportEmailBodyValediction | Valediction used in the body of report emails | Thank you |

### What's next

Create your first report with the Report Manager. We also have example reports already packaged with Report Manager. You can also clone an existing report.

-


## Create a new report

> Source: https://docs.connectwise.com/ScreenConnect_Documentation/Supported_extensions/Administration/Report_Manager/Create_a_new_report  
> Copied 2026-10-17 (ConnectWise documentation, for reference; the live page may have changed).

##  Create a new report

 ### Introduction

This page will explain how to create a new report with the Report Manager extension.

**Tip: **View descriptions of our example reports to help get you started with the Report Manager.

### Launch the Report Manager

From the Administration page, click the **Extras Menu** and select **Report Manager**.

**Note:** Depending on your theme, you might see this icon in the upper right-hand corner.

### Create a new report

To create a new report, click on the "New" menu item in the Report Manager's toolbar. Type the name of your report, and then press the enter/carriage-return key.

**Tip:** If you do not enter a name for the new report, the Report Manager will use the default name specified in the extension’s settings. By default, the name is "My Report."

Next you will be prompted to select an "aggregation type" for your report, which will determine which fields can be used for your report. There are two options: **ungrouped** and **grouped**.

#### Creating an ungrouped report

##### 1. Select the **Ungrouped** aggregation type

##### 2. Choose your report type from the drop-down menu

Report type options include:

- Session
- SessionConnection
- SessionConnectionEvent
- SessionEvent

You can review each report type in the "Types of reports" section of the Report Manager document.

##### 3. Pick one or more **Select** fields

Choose each select field from the "Available" list box, then click on the arrow buttons to add or remove fields to your "Selected" list box.

**Tip:** Hover over each select field to view a tooltip with its definition.

You can also reorder order your “Selected” list box by using the arrow buttons to the right of the list box.

**Tip:** You can highlight multiple select fields by holding down the CTRL key.

##### 4. Optional: Add a filter using standard SQL operators

You can add an optional filter to further reduce your output. The syntax for the Report Manager is very similar to the SQL syntax in our session groups filters.

**Tip:** Use the list of fields in the **Select Fields** box to find properties for your filter.

An example filter that will retrieve all disconnected sessions may look like:

```

EventType='Disconnected'
```

##### 5. Set an item limit

To limit the number of outputted rows, you can edit the Item Limit field. The default limit is 10,000 items.

#### Creating a grouped report

##### 1. Select the **Grouped** aggregation type

##### 2. Choose your report type

Report type options include:

- Session
- SessionConnection
- SessionConnectionEvent
- SessionEvent

You can review each report type in the Types of reports section of the Report Manager document.

##### 3. Choose at least one group field

Select group fields from the “Available” list box, then click on the arrow buttons to add or remove fields to your “Selected” list box. You can also reorder fields added to your “Selected” list box by using the arrow buttons to the right of the list box.

**Warning:** At least one group field must be moved into the "Selected" box to run the report.

You can also reorder your “Selected” list box by using the arrow buttons to the right of the list box.

**Tip:** You can highlight multiple group fields by holding down the CTRL key.

#####

##### 4. Optional: Add one or more **Select** fields

**Select fields** are optional, but they can add additional columns of information to your grouped report.

**Tip:** Your grouped report will automatically include a "Count" column if you do not choose any "select fields" when creating your report.

Choose each select field from the "Available" list box, then click on the arrow buttons to add or remove fields to your "Selected" list box.

**Tip:** Hover over each select field to view a tooltip with its definition.

You can also reorder order your “Selected” list box by using the arrow buttons to the right of the list box.

**Tip:** You can highlight multiple select fields by holding down the CTRL key.

#####

##### 5. Optional: Add a filter to your group field(s)

You can add an optional filter to further reduce your output. The syntax for the Report Manager is very similar to the SQL syntax in our session groups filters.

When constructing your filter, you can use the properties defined in the "**Group Fields**" list box.

**Tip:** Use the list of fields in the "Group Fields" box to find properties for your filter.

An example filter that will retrieve all disconnected sessions may look like:

```

EventType='Disconnected'
```

##### 6. Optional: Add an aggregate filter to your select fields

Use the names of fields in “**Select Fields**” list box to perform an additional filter on your grouped results.

**Tip:** Use the list of fields in the "Select Fields" box to find properties for your filter.

An example filter that will retrieve sessions with a count greater than or equal to five may look like:

```

Count >= 5
```

##### 7. Set an item limit

To limit the number of outputted rows, you can edit the Item Limit field. The default limit is 10,000 items.

### What's next

If you get stuck, try reviewing our example reports that you can clone for your own reports. After you've finished creating your report, you can run your report and email it to a recipient.

-


## Run a report

> Source: https://docs.connectwise.com/ScreenConnect_Documentation/Supported_extensions/Administration/Report_Manager/Run_a_report  
> Copied 2026-10-17 (ConnectWise documentation, for reference; the live page may have changed).

##  Run a report

 ### Introduction

This page explains how to run a report from within the Report Manager extension.

### Launch the Report Manager

From the Administration page, click the **Extras Menu** and select **Report Manager**.

**Note:** Depending on your theme, you might see this icon in the upper right-hand corner.

### Run a report

#### 1. Select **Run Options**

Click the "Run Options" item from the top menu of the extension

#### 2. Select output type

Select your report output type from the drop-down list. The output options are:

- CSV
- XML
- JSON

#### 3. Run your report

Click **Download Report**. You can also click **Copy URL** to copy a link that will generate a report based on your selected output format.

### What's next

Email your report to a recipient.

-


## Example reports

> Source: https://docs.connectwise.com/ScreenConnect_Documentation/Supported_extensions/Administration/Report_Manager/Example_reports  
> Copied 2026-10-17 (ConnectWise documentation, for reference; the live page may have changed).

##  Example reports

 ### Introduction

The Report Manager extension has example reports that have already been prepared. This section will explain these example reports.

**Note**: If you’ve ever modified the list of reports by adding or editing an existing report, you may not see all of the example reports.

### Session Connection Example

The Session Connection Example is a grouped report that groups the output by participant name. The report also retrieves hosts that have connected to an Access session, and the example report includes the following columns:

- Minimum duration in seconds
- Maximum duration in seconds
- Total duration in seconds
- Average duration in seconds
- Count (number of connections to an Access session)
- First connected time date
- Last connected time date

### Session Event Example

The Session Event Example report is an ungrouped report that outputs all "AddedNote" session events in which a host has added the note "malware" to a machine. For each "AddedNote" session event, the report outputs the following information:

- Name of the session to which the note was added
- Date the note was added
- Full text of the note

### Session Example

The Session Example report is an ungrouped report. The report will show all sessions that have the text, "Company A" in their second custom field (CustomProperty2), and the report will also display the cumulative duration of all host and guest connections to each session.

The columns in the output will include:

- Name of the session
- CustomProperty2 (which should be "Company A")
- Cumulative host duration in seconds
- Cumulative guest duration in seconds

### Security Event Example

The Security Event Example report is an grouped report that groups the output by security events including LoginAttempt, LogoutAttempt, ChangePasswordAttempt, and ResetPasswordAttempt.

This report groups sessions by their corresponding security event. The output of the report includes columns for:

- Event ID
- Event type
- Operation result
- Network address
- User name
- User agent
- User source
- The date of the first occurrence
- The date of the last occurrence
- The number of session connection events in each group

### What's next

Create your own report or run one of these example reports.

-

