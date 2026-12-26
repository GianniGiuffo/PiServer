#Requires -RunAsAdministrator
[CmdletBinding()]
param([string]$GamingUser = 'gaming')

$ErrorActionPreference = 'Stop'
$key = 'HKLM:\SOFTWARE\Microsoft\Windows NT\CurrentVersion\Winlogon'
$user = Get-ItemPropertyValue -LiteralPath $key -Name DefaultUserName
if ($user -ne $GamingUser) {
    throw "Autologon non appartiene a '$GamingUser'. Nessuna modifica."
}

# Disable the next automatic sign-in first. Never read or export a password.
Set-ItemProperty -LiteralPath $key -Name AutoAdminLogon -Value '0' -Type String
if ((Get-ItemPropertyValue -LiteralPath $key -Name AutoAdminLogon) -ne '0') {
    throw 'Disattivazione di AutoAdminLogon non riuscita.'
}
if ((Get-Item -LiteralPath $key).GetValueNames() -contains 'DefaultPassword') {
    Remove-ItemProperty -LiteralPath $key -Name DefaultPassword
}

# Sysinternals Autologon stores DefaultPassword in LSA. Passing NULL deletes
# that single value. The account password and user profile are unaffected.
Add-Type -TypeDefinition @'
using System;
using System.Runtime.InteropServices;
public static class GamingAutologon {
    [StructLayout(LayoutKind.Sequential)]
    struct Attributes {
        public uint Length;
        public IntPtr Root, Name;
        public uint Flags;
        public IntPtr Security, Quality;
    }
    [StructLayout(LayoutKind.Sequential, CharSet = CharSet.Unicode)]
    struct KeyName {
        public ushort Length, MaximumLength;
        [MarshalAs(UnmanagedType.LPWStr)] public string Buffer;
    }
    [DllImport("advapi32.dll")]
    static extern uint LsaOpenPolicy(IntPtr system, ref Attributes attributes, uint access, out IntPtr policy);
    [DllImport("advapi32.dll")]
    static extern uint LsaStorePrivateData(IntPtr policy, ref KeyName key, IntPtr value);
    [DllImport("advapi32.dll")]
    static extern uint LsaClose(IntPtr policy);
    public static void RemoveSavedPassword() {
        var attributes = new Attributes { Length = (uint)Marshal.SizeOf(typeof(Attributes)) };
        IntPtr policy;
        uint status = LsaOpenPolicy(IntPtr.Zero, ref attributes, 0x20, out policy);
        if (status != 0) throw new Exception("LsaOpenPolicy: " + status.ToString("X8"));
        try {
            const string name = "DefaultPassword";
            var key = new KeyName { Buffer = name, Length = (ushort)(name.Length * 2),
                                    MaximumLength = (ushort)(name.Length * 2 + 2) };
            status = LsaStorePrivateData(policy, ref key, IntPtr.Zero);
            if (status != 0 && status != 0xC0000034)
                throw new Exception("LsaStorePrivateData: " + status.ToString("X8"));
        } finally { LsaClose(policy); }
    }
}
'@
[GamingAutologon]::RemoveSavedPassword()
