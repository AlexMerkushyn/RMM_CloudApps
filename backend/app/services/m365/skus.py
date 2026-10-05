"""
Display names of Microsoft 365 licenses (skuPartNumber → product name; from Microsoft's "Product names and service plan
identifiers for licensing" list) and the free / self-service SKUs that are not counted as paid licenses.
An unknown part number is shown prettified ("EXCHANGE_S_FOUNDATION" → "Exchange S Foundation").
"""

NAMES = {
    "O365_BUSINESS_ESSENTIALS": "Microsoft 365 Business Basic",
    "O365_BUSINESS_PREMIUM": "Microsoft 365 Business Standard",
    "SPB": "Microsoft 365 Business Premium",
    "O365_BUSINESS": "Microsoft 365 Apps for business",
    "SMB_BUSINESS": "Microsoft 365 Apps for business",
    "SMB_BUSINESS_ESSENTIALS": "Microsoft 365 Business Basic",
    "SMB_BUSINESS_PREMIUM": "Microsoft 365 Business Standard",
    "Microsoft_365_Business_Basic_EEA_(no_Teams)": "Microsoft 365 Business Basic (ללא Teams)",
    "Microsoft_365_Business_Standard_EEA_(no_Teams)": "Microsoft 365 Business Standard (ללא Teams)",
    "Microsoft_365_Business_Premium_(no_Teams)": "Microsoft 365 Business Premium (ללא Teams)",
    "Microsoft_365_Business_Premium_Donation_(Non_Profit_Pricing)": "Microsoft 365 Business Premium (עמותות)",
    "OFFICESUBSCRIPTION": "Microsoft 365 Apps for enterprise",
    "STANDARDPACK": "Office 365 E1",
    "STANDARDWOFFPACK": "Office 365 E2",
    "ENTERPRISEPACK": "Office 365 E3",
    "ENTERPRISEPREMIUM": "Office 365 E5",
    "ENTERPRISEPREMIUM_NOPSTNCONF": "Office 365 E5 (ללא שיחות)",
    "DESKLESSPACK": "Office 365 F3",
    "SPE_E3": "Microsoft 365 E3",
    "SPE_E5": "Microsoft 365 E5",
    "SPE_F1": "Microsoft 365 F3",
    "M365_F1": "Microsoft 365 F1",
    "SPE_E3_NOTEAMS": "Microsoft 365 E3 (ללא Teams)",
    "O365_w/o_Teams_Bundle_M3": "Microsoft 365 E3 (ללא Teams)",
    "DEVELOPERPACK_E5": "Microsoft 365 E5 Developer",
    "EXCHANGESTANDARD": "Exchange Online (Plan 1)",
    "EXCHANGEENTERPRISE": "Exchange Online (Plan 2)",
    "EXCHANGEDESKLESS": "Exchange Online Kiosk",
    "EXCHANGEESSENTIALS": "Exchange Online Essentials",
    "EXCHANGEARCHIVE_ADDON": "Exchange Online Archiving",
    "EXCHANGEARCHIVE": "Exchange Online Archiving",
    "EXCHANGE_S_ESSENTIALS": "Exchange Online Essentials",
    "EOP_ENTERPRISE": "Exchange Online Protection",
    "ATP_ENTERPRISE": "Microsoft Defender for Office 365 (Plan 1)",
    "THREAT_INTELLIGENCE": "Microsoft Defender for Office 365 (Plan 2)",
    "MDATP_XPLAT": "Microsoft Defender for Endpoint P2",
    "DEFENDER_ENDPOINT_P1": "Microsoft Defender for Endpoint P1",
    "MDE_SMB": "Microsoft Defender for Business",
    "AAD_PREMIUM": "Microsoft Entra ID P1",
    "AAD_PREMIUM_P2": "Microsoft Entra ID P2",
    "EMS": "Enterprise Mobility + Security E3",
    "EMSPREMIUM": "Enterprise Mobility + Security E5",
    "INTUNE_A": "Microsoft Intune Plan 1",
    "INTUNE_A_D": "Microsoft Intune Plan 1 for devices",
    "WIN10_PRO_ENT_SUB": "Windows 10/11 Enterprise E3",
    "WIN10_VDA_E3": "Windows 10/11 Enterprise E3",
    "WIN_DEF_ATP": "Microsoft Defender for Endpoint",
    "PROJECTPROFESSIONAL": "Project Plan 3",
    "PROJECTPREMIUM": "Project Plan 5",
    "PROJECT_P1": "Project Plan 1",
    "PROJECTESSENTIALS": "Project Online Essentials",
    "VISIOCLIENT": "Visio Plan 2",
    "VISIOONLINE_PLAN1": "Visio Plan 1",
    "POWER_BI_PRO": "Power BI Pro",
    "PBI_PREMIUM_PER_USER": "Power BI Premium Per User",
    "POWERAPPS_PER_USER": "Power Apps Premium",
    "FLOW_PER_USER": "Power Automate Premium",
    "MCOEV": "Microsoft Teams Phone Standard",
    "MCOMEETADV": "Microsoft 365 Audio Conferencing",
    "MCOPSTN1": "Domestic Calling Plan",
    "MCOSTANDARD": "Skype for Business Online (Plan 2)",
    "PHONESYSTEM_VIRTUALUSER": "Teams Phone Resource Account",
    "Microsoft_Teams_Premium": "Microsoft Teams Premium",
    "Microsoft_Teams_Rooms_Basic": "Teams Rooms Basic",
    "Microsoft_Teams_Rooms_Pro": "Teams Rooms Pro",
    "MEETING_ROOM": "Teams Rooms Standard",
    "Teams_Ess": "Microsoft Teams Essentials",
    "TEAMS_ESSENTIALS_AAD": "Microsoft Teams Essentials",
    "Microsoft_Teams_EEA_New": "Microsoft Teams EEA",
    "Microsoft_365_Copilot": "Microsoft 365 Copilot",
    "Microsoft_Copilot_for_Microsoft_365": "Microsoft 365 Copilot",
    "RIGHTSMANAGEMENT": "Azure Information Protection P1",
    "SHAREPOINTSTANDARD": "SharePoint (Plan 1)",
    "SHAREPOINTENTERPRISE": "SharePoint (Plan 2)",
    "SHAREPOINTSTORAGE": "Office 365 Extra File Storage",
    "WACONEDRIVESTANDARD": "OneDrive (Plan 1)",
    "WACONEDRIVEENTERPRISE": "OneDrive (Plan 2)",
    "DYN365_ENTERPRISE_PLAN1": "Dynamics 365 Plan",
    "D365_SALES_PRO": "Dynamics 365 Sales Professional",
    "DYN365_BUSCENTRAL_ESSENTIAL": "Dynamics 365 Business Central Essentials",
    # free / self-service / viral
    "FLOW_FREE": "Power Automate Free",
    "POWER_BI_STANDARD": "Power BI (חינם)",
    "POWERAPPS_VIRAL": "Power Apps Trial",
    "POWERAPPS_DEV": "Power Apps Developer",
    "TEAMS_EXPLORATORY": "Teams Exploratory",
    "Microsoft_Teams_Exploratory_Dept": "Teams Exploratory",
    "TEAMS_FREE": "Teams (חינם)",
    "STREAM": "Microsoft Stream",
    "WINDOWS_STORE": "Windows Store for Business",
    "MICROSOFT_BUSINESS_CENTER": "Microsoft Business Center",
    "CCIBOTS_PRIVPREV_VIRAL": "Power Virtual Agents Trial",
    "RIGHTSMANAGEMENT_ADHOC": "Rights Management Adhoc",
    "MCOCAP": "Teams Shared Devices",
    "PROJECT_MADEIRA_PREVIEW_IW_SKU": "Dynamics 365 Business Central (Preview)",
    "Microsoft_365_Copilot_Chat": "Microsoft 365 Copilot Chat (חינם)",
    "FORMS_PRO": "Dynamics 365 Customer Voice Trial",
    "DYN365_ENTERPRISE_P1_IW": "Dynamics 365 P1 Trial",
    "MICROSOFT_REMOTE_ASSIST": "Dynamics 365 Remote Assist",
}

FREE = {
    "FLOW_FREE", "POWER_BI_STANDARD", "POWERAPPS_VIRAL", "POWERAPPS_DEV", "TEAMS_EXPLORATORY", "Microsoft_Teams_Exploratory_Dept",
    "TEAMS_FREE", "STREAM", "WINDOWS_STORE", "MICROSOFT_BUSINESS_CENTER", "CCIBOTS_PRIVPREV_VIRAL", "RIGHTSMANAGEMENT_ADHOC",
    "PROJECT_MADEIRA_PREVIEW_IW_SKU", "Microsoft_365_Copilot_Chat", "FORMS_PRO", "DYN365_ENTERPRISE_P1_IW",
}

# Part numbers that give a mailbox (a user without one of these and without an Exchange plan is not a mail user)
MAILBOX_HINT = ("EXCHANGE", "O365_BUSINESS_ESSENTIALS", "O365_BUSINESS_PREMIUM", "SPB", "ENTERPRISEPACK", "ENTERPRISEPREMIUM",
                "STANDARDPACK", "SPE_", "DESKLESSPACK", "M365_F1", "Microsoft_365_Business")


def name_of(part_number: str | None) -> str:
    p = (part_number or "").strip()
    if not p:
        return "רישיון לא מזוהה"
    if p in NAMES:
        return NAMES[p]
    return " ".join(w.capitalize() if w.isupper() else w for w in p.replace("_", " ").split())


def is_free(part_number: str | None) -> bool:
    p = part_number or ""
    return p in FREE or p.endswith("_VIRAL") or p.endswith("_FREE")
