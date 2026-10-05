"""
A demo tenant (mode "demo"): the same interface as GraphClient with generated data — to see and test the module
before a real tenant is connected (and in the e2e). Nothing leaves the server. A demo tenant is never pushed to a real
Priority (services/m365/priority_push.py refuses it).
"""
import hashlib
import random
from datetime import datetime, timedelta, timezone

from app.services.m365.graph import GraphError, PERMISSIONS

FIRST = ["דנה", "יוסי", "מיכל", "אבי", "רונית", "עומר", "נועה", "איתי", "שירה", "משה", "תמר", "אלון", "הילה", "גיל", "ליאת",
         "רועי", "מאיה", "עידו", "קרן", "דוד", "יעל", "נדב", "אורית", "ברק"]
LAST = ["כהן", "לוי", "מזרחי", "פרץ", "ביטון", "אברהם", "פרידמן", "שפירא", "גולן", "אזולאי", "דהן", "חדד", "רוזן", "בן דוד"]
LATIN = ["dana", "yossi", "michal", "avi", "ronit", "omer", "noa", "itay", "shira", "moshe", "tamar", "alon", "hila", "gil",
         "liat", "roi", "maya", "ido", "keren", "david", "yael", "nadav", "orit", "barak"]
TITLES = ["מנהל/ת חשבונות", "רכז/ת לוגיסטיקה", "אנליסט/ית", "מנהל/ת משרד", "נציג/ת מכירות", "מהנדס/ת", "מנכ\"ל", "סמנכ\"ל כספים"]
DEPTS = ["כספים", "לוגיסטיקה", "מכירות", "הנהלה", "תפעול", "הנדסה"]

SKUS = [  # skuId, part, enabled, consumed
    ("cbdc14ab-d96c-4c30-b9f4-6ada7cdc1d46", "SPB", 22, 18),
    ("3b555118-da6a-4418-894f-7df1e2096870", "O365_BUSINESS_ESSENTIALS", 5, 5),
    ("4b9405b0-7788-4568-add1-99614e613b69", "EXCHANGESTANDARD", 4, 1),
    ("f30db892-07e9-47e9-837c-80727f46fd3d", "FLOW_FREE", 10000, 3),
]


def _iso(d: datetime) -> str:
    return d.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


class DemoGraph:
    def __init__(self, tenant_id: str, on_request=None):
        self.tenant_id = tenant_id
        self.roles = sorted(p for p, _ in PERMISSIONS)
        seed = int(hashlib.sha1(tenant_id.encode()).hexdigest()[:8], 16)
        rnd = random.Random(seed)
        now = datetime.now(timezone.utc)
        self.domain = f"demo{seed % 1000}.onmicrosoft.com"
        self.users, self.reg, self.req, self.signin = [], {}, {}, {}
        self.activity, self.mailbox, self.onedrive = [], [], []
        people = list(range(len(FIRST)))
        for i in people:
            uid = f"00000000-0000-4000-8000-{seed % 10**6:06d}{i:06d}"
            first, last = FIRST[i], LAST[i % len(LAST)]
            upn = f"{LATIN[i]}@{self.domain}"
            enabled = i not in (5, 17)
            lic = [] if i in (9,) else [SKUS[0][0]] if i < 18 else [SKUS[1][0]]
            if i in (0, 3):
                lic.append(SKUS[2][0])
            self.users.append({
                "id": uid, "displayName": f"{first} {last}", "givenName": first, "surname": last, "mail": upn, "userPrincipalName": upn,
                "mobilePhone": f"05{rnd.randint(0, 9)}-{rnd.randint(1000000, 9999999)}" if i % 4 else None,
                "businessPhones": [f"03-{rnd.randint(5000000, 7999999)}"] if i % 3 == 0 else [],
                "faxNumber": None, "jobTitle": TITLES[i % len(TITLES)], "department": DEPTS[i % len(DEPTS)],
                "officeLocation": "תל אביב" if i % 2 else "חיפה", "companyName": "חברת הדגמה בע\"מ", "employeeId": str(1000 + i),
                "city": "תל אביב", "country": "Israel", "streetAddress": "הברזל 3", "usageLocation": "IL", "preferredLanguage": "he-IL",
                "accountEnabled": enabled, "userType": "Member", "createdDateTime": _iso(now - timedelta(days=30 + i * 40)),
                "lastPasswordChangeDateTime": _iso(now - timedelta(days=i * 13)), "onPremisesSyncEnabled": None,
                "assignedLicenses": [{"skuId": s} for s in lic],
                "manager": {"displayName": f"{FIRST[6]} {LAST[6]}"} if i not in (6,) else None,
            })
            registered = i % 5 != 2
            self.reg[uid] = {"id": uid, "isMfaRegistered": registered, "isMfaCapable": registered and enabled,
                             "methodsRegistered": ["microsoftAuthenticatorPush", "mobilePhone"] if registered else [],
                             "defaultMfaMethod": "microsoftAuthenticatorPush" if registered else "none",
                             "isAdmin": i in (6, 7, 12), "isSsprRegistered": registered}
            self.req[uid] = "enforced" if i % 7 == 0 else "disabled"
            self.signin[uid] = None if i == 11 else _iso(now - timedelta(days=(i * 3) % 50, hours=i))
            last_days = (i * 3) % 50
            act = (now - timedelta(days=last_days)).strftime("%Y-%m-%d")
            self.activity.append({"User Principal Name": upn, "Display Name": f"{first} {last}", "Is Deleted": "False",
                                  "Exchange Last Activity Date": act, "OneDrive Last Activity Date": act if i % 2 else "",
                                  "SharePoint Last Activity Date": "", "Teams Last Activity Date": act})
            used = rnd.randint(1, 48) * 1024 ** 3
            self.mailbox.append({"User Principal Name": upn, "Display Name": f"{first} {last}", "Recipient Type": "User",
                                 "Storage Used (Byte)": str(used if i != 8 else int(48.5 * 1024 ** 3)), "Item Count": str(rnd.randint(500, 90000)),
                                 "Prohibit Send/Receive Quota (Byte)": str(50 * 1024 ** 3), "Last Activity Date": act})
            self.onedrive.append({"Owner Principal Name": upn, "Storage Used (Byte)": str(rnd.randint(1, 900) * 1024 ** 3 // 10),
                                  "Storage Allocated (Byte)": str(1024 ** 4), "File Count": str(rnd.randint(10, 9000)), "Last Activity Date": act})
        # a shared mailbox, a meeting room and a guest
        for n, (name, upn, typ) in enumerate([("הנהלת חשבונות", f"billing@{self.domain}", "Shared"),
                                             ("חדר ישיבות", f"room1@{self.domain}", "Room")]):
            uid = f"00000000-0000-4000-9000-{seed % 10**6:06d}{n:06d}"
            self.users.append({"id": uid, "displayName": name, "userPrincipalName": upn, "mail": upn, "accountEnabled": False,
                               "userType": "Member", "assignedLicenses": [], "businessPhones": [],
                               "createdDateTime": _iso(now - timedelta(days=400))})
            self.mailbox.append({"User Principal Name": upn, "Display Name": name, "Recipient Type": typ,
                                 "Storage Used (Byte)": str(3 * 1024 ** 3), "Prohibit Send/Receive Quota (Byte)": str(50 * 1024 ** 3)})
        self.users.append({"id": f"00000000-0000-4000-a000-{seed % 10**6:06d}000001", "displayName": "Partner Guest",
                           "userPrincipalName": f"guest_partner.com#EXT#@{self.domain}", "mail": "guest@partner.com",
                           "accountEnabled": True, "userType": "Guest", "assignedLicenses": [], "businessPhones": []})
        self.subs = [
            {"id": "sub-1", "skuId": SKUS[0][0], "skuPartNumber": "SPB", "status": "Enabled", "totalLicenses": 20, "isTrial": False,
             "createdDateTime": _iso(now - timedelta(days=500)), "nextLifecycleDateTime": _iso(now + timedelta(days=17))},
            {"id": "sub-2", "skuId": SKUS[0][0], "skuPartNumber": "SPB", "status": "Enabled", "totalLicenses": 2, "isTrial": False,
             "createdDateTime": _iso(now - timedelta(days=60)), "nextLifecycleDateTime": _iso(now + timedelta(days=305))},
            {"id": "sub-3", "skuId": SKUS[1][0], "skuPartNumber": "O365_BUSINESS_ESSENTIALS", "status": "Warning", "totalLicenses": 5,
             "isTrial": False, "createdDateTime": _iso(now - timedelta(days=380)), "nextLifecycleDateTime": _iso(now + timedelta(days=9))},
            {"id": "sub-4", "skuId": SKUS[2][0], "skuPartNumber": "EXCHANGESTANDARD", "status": "Enabled", "totalLicenses": 4, "isTrial": True,
             "createdDateTime": _iso(now - timedelta(days=20)), "nextLifecycleDateTime": _iso(now + timedelta(days=10))},
        ]

    async def token(self) -> str:
        return "demo"

    async def get(self, path: str, params=None, headers=None):
        if path.startswith("/v1.0/organization"):
            return {"value": [{"id": self.tenant_id, "displayName": "חברת הדגמה בע\"מ (הדגמה)", "tenantType": "AAD",
                               "verifiedDomains": [{"name": self.domain, "isDefault": True, "isInitial": True}],
                               "createdDateTime": "2019-03-01T10:00:00Z", "countryLetterCode": "IL", "city": "תל אביב"}]}
        if path.startswith("/v1.0/policies/identitySecurityDefaultsEnforcementPolicy"):
            return {"isEnabled": False}
        if path.startswith("/v1.0/subscribedSkus"):
            return {"value": [{"skuId": s, "skuPartNumber": p, "capabilityStatus": "Enabled", "consumedUnits": c, "appliesTo": "User",
                               "prepaidUnits": {"enabled": e, "warning": 5 if p == "O365_BUSINESS_ESSENTIALS" else 0, "suspended": 0}}
                              for s, p, e, c in SKUS]}
        return {"value": await self.get_all(path, params)}

    async def get_all(self, path: str, params=None, headers=None, limit: int = 20000):
        p = path.split("?")[0]
        sel = (params or {}).get("$select", "")
        if p == "/v1.0/users" and "signInActivity" in sel:
            return [{"id": u["id"], "signInActivity": {"lastSignInDateTime": self.signin.get(u["id"])}} for u in self.users]
        if p == "/v1.0/users":
            return self.users
        if p == "/v1.0/directory/subscriptions":
            return self.subs
        if p == "/v1.0/reports/authenticationMethods/userRegistrationDetails":
            return list(self.reg.values())
        if p == "/v1.0/directoryRoles":
            admins = [u["id"] for i, u in enumerate(self.users) if i in (6, 7, 12)]
            return [{"displayName": "Global Administrator", "members": [{"id": admins[0]}, {"id": admins[1]}]},
                    {"displayName": "User Administrator", "members": [{"id": admins[2]}]}]
        if p == "/v1.0/identity/conditionalAccess/policies":
            raise GraphError("HTTP 403: tenant without Entra ID P1", 403, "Authentication_RequestFromNonPremiumTenantOrB2CTenant")
        if p in ("/v1.0/subscribedSkus", "/v1.0/organization"):
            return (await self.get(p)).get("value", [])
        return []

    async def batch_get(self, paths, version="v1.0"):
        out = {}
        for p in paths:
            uid = p.split("/")[2]
            if p.endswith("/authentication/requirements"):
                out[p] = (200, {"perUserMfaState": self.req.get(uid, "disabled")})
            else:
                out[p] = (200, {"value": []})
        return out

    async def report_csv(self, name: str, period: str = "D30"):
        return {"getOffice365ActiveUserDetail": self.activity, "getMailboxUsageDetail": self.mailbox,
                "getOneDriveUsageAccountDetail": self.onedrive}.get(name, [])
