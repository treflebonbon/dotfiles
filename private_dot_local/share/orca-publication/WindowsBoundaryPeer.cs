using System;
using System.Runtime.InteropServices;
using System.Security.Cryptography;
using System.Text;
using Microsoft.Win32.SafeHandles;

internal static class WindowsBoundaryPeer
{
    private const string KeyName = "OrcaPublicationTest714717724";
    private static readonly CngProvider Provider = new CngProvider("Microsoft Platform Crypto Provider");

    [DllImport("ncrypt.dll", EntryPoint = "NCryptSignHash")]
    private static extern int SignHash(
        SafeNCryptKeyHandle key,
        IntPtr paddingInfo,
        byte[] hash,
        int hashLength,
        byte[] signature,
        int signatureLength,
        out int resultLength,
        int flags);

    [DllImport("ncrypt.dll", EntryPoint = "NCryptSetProperty", CharSet = CharSet.Unicode)]
    private static extern int SetProperty(
        SafeNCryptKeyHandle key,
        string propertyName,
        ref IntPtr value,
        int valueLength,
        int flags);

    [DllImport("kernel32.dll", EntryPoint = "GetConsoleWindow")]
    private static extern IntPtr GetConsoleWindow();

    private static int Main(string[] arguments)
    {
        if (arguments.Length != 1 || (arguments[0] != "silent" && arguments[0] != "interactive"))
            return 2;

        var keyName = Console.ReadLine();
        if (!String.Equals(keyName, KeyName, StringComparison.Ordinal)) return 3;
        byte[] expectedPublicBlob;
        byte[] message;
        try
        {
            expectedPublicBlob = Convert.FromBase64String(Console.ReadLine());
            message = Convert.FromBase64String(Console.ReadLine());
        }
        catch (FormatException)
        {
            return 4;
        }
        if (expectedPublicBlob.Length != 72 || message.Length == 0) return 5;

        CngKey key;
        try
        {
            var options = arguments[0] == "silent" ? CngKeyOpenOptions.Silent : CngKeyOpenOptions.None;
            key = CngKey.Open(KeyName, Provider, options);
        }
        catch (CryptographicException error)
        {
            Console.WriteLine("OPEN_REJECTED_0x" + error.HResult.ToString("X8"));
            return 0;
        }

        using (key)
        using (var digest = SHA256.Create())
        {
            if (arguments[0] == "interactive")
            {
                var window = GetConsoleWindow();
                if (window == IntPtr.Zero)
                {
                    Console.WriteLine("INTERACTIVE_WINDOW_UNAVAILABLE");
                    return 0;
                }
                int windowStatus = SetProperty(key.Handle, "HWND Handle", ref window, IntPtr.Size, 0);
                if (windowStatus != 0)
                {
                    Console.WriteLine("INTERACTIVE_WINDOW_REJECTED_0x" + windowStatus.ToString("X8"));
                    return 0;
                }
            }
            var publicBlob = key.Export(CngKeyBlobFormat.EccPublicBlob);
            if (!Equal(publicBlob, expectedPublicBlob)) return 6;
            var hash = digest.ComputeHash(message);
            var signature = new byte[64];
            int used;
            int flags = arguments[0] == "silent" ? 0x40 : 0;
            int status = SignHash(key.Handle, IntPtr.Zero, hash, hash.Length, signature, signature.Length, out used, flags);
            if (status != 0)
            {
                Console.WriteLine("SIGN_REJECTED_0x" + status.ToString("X8"));
                return 0;
            }
            if (used != signature.Length)
            {
                Console.WriteLine("INVALID_SIGNATURE_LENGTH");
                return 0;
            }
            using (var verificationKey = CngKey.Import(publicBlob, CngKeyBlobFormat.EccPublicBlob))
            using (var verifier = new ECDsaCng(verificationKey))
            {
                Console.WriteLine(verifier.VerifyHash(hash, signature)
                    ? "SIGNED_AND_VERIFIED"
                    : "SIGNATURE_DID_NOT_VERIFY");
            }
        }
        return 0;
    }

    private static bool Equal(byte[] left, byte[] right)
    {
        if (left.Length != right.Length) return false;
        int difference = 0;
        for (int index = 0; index < left.Length; index++) difference |= left[index] ^ right[index];
        return difference == 0;
    }
}
