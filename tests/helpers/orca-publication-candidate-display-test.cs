using System;
using System.Collections.Generic;
using System.IO;
using System.Reflection;
using System.Security.Cryptography;
using System.Text;
using System.Threading;
using System.Web.Script.Serialization;
using System.Windows.Forms;

namespace OrcaPublication
{
    internal static class CandidateDisplayTest
    {
        private static string Hex(byte[] value)
        {
            var builder = new StringBuilder(value.Length * 2);
            foreach (var item in value) builder.Append(item.ToString("x2"));
            return builder.ToString();
        }

        private static bool HasFixedDemoNoSendLabel(Control control)
        {
            var label = control as Label;
            if (label != null
                && label.Text.Contains("demo-0096")
                && label.Text.Contains("送信しません"))
                return true;
            foreach (Control child in control.Controls)
                if (HasFixedDemoNoSendLabel(child)) return true;
            return false;
        }

        private static bool ApiRequestsKeepTheTrustedOrigin()
        {
            const string origin = "http://localhost:41234";
            const BindingFlags instanceMethod = BindingFlags.Instance | BindingFlags.NonPublic;
            var requestFactory = typeof(PublicationForm).GetMethod(
                "CreateApiRequest", instanceMethod);
            var api = typeof(PublicationForm).GetMethod("Api", instanceMethod);
            if (requestFactory == null || api == null) return false;

            using (var form = new PublicationForm(origin, "demo-0096", "unused"))
            {
                var get = (System.Net.HttpWebRequest)requestFactory.Invoke(
                    form, new object[] { "/api/candidates/demo-0096", "GET" });
                var post = (System.Net.HttpWebRequest)requestFactory.Invoke(
                    form, new object[] { "/api/registration/revoke", "POST" });
                if (get.RequestUri.Host != "127.0.0.1"
                    || get.RequestUri.Port != 41234
                    || get.Host != "localhost:41234"
                    || get.AllowAutoRedirect
                    || get.Proxy != null
                    || post.RequestUri.Host != "127.0.0.1"
                    || post.Host != "localhost:41234"
                    || post.Headers["Origin"] != origin
                    || post.AllowAutoRedirect
                    || post.Proxy != null
                    || (string)api.Invoke(form, new object[] { "/api/candidates/demo-0096" })
                        != origin + "/api/candidates/demo-0096")
                    return false;
            }

            using (var untrusted = new PublicationForm("http://example.invalid:41234", "demo-0096", "unused"))
            {
                try
                {
                    requestFactory.Invoke(
                        untrusted, new object[] { "/api/candidates/demo-0096", "GET" });
                    return false;
                }
                catch (TargetInvocationException error)
                {
                    return error.InnerException is InvalidOperationException;
                }
            }
        }

        private static bool PreflightRequiresBrowserAccessBeforeRegistration()
        {
            const string origin = "http://localhost:41234";
            const BindingFlags instanceMethod = BindingFlags.Instance | BindingFlags.NonPublic;
            using (var form = new PublicationForm(
                origin, "demo-0096", "unused", true,
                "orca-publication-test.A1b2C3"))
            {
                var open = typeof(PublicationForm).GetMethod(
                    "OpenPreflightPage", instanceMethod);
                var accept = typeof(PublicationForm).GetMethod(
                    "AcceptPreflightStatus", instanceMethod);
                var confirm = typeof(PublicationForm).GetMethod(
                    "ConfirmTestPreflight", instanceMethod);
                var canBegin = typeof(PublicationForm).GetMethod(
                    "CanBeginTestRegistration", instanceMethod);
                if (open == null || accept == null || confirm == null || canBegin == null) return false;
                if ((bool)canBegin.Invoke(form, null)) return false;

                var start = new Dictionary<string, object> { { "code", "ABCD23" } };
                string openedAddress = null;
                var browser = new Action<string>(address => openedAddress = address);
                if (!(bool)open.Invoke(form, new object[] { start, browser })
                    || openedAddress != origin + "/preflight"
                    || (bool)canBegin.Invoke(form, null))
                    return false;

                var unseen = new Dictionary<string, object>
                {
                    { "seen", false }, { "code", "ABCD23" },
                };
                var wrongProcess = new Dictionary<string, object>
                {
                    { "seen", true }, { "code", "XYZ789" },
                };
                var seen = new Dictionary<string, object>
                {
                    { "seen", true }, { "code", "ABCD23" },
                };
                if ((bool)accept.Invoke(form, new object[] { unseen })
                    || (bool)canBegin.Invoke(form, null)
                    || (bool)accept.Invoke(form, new object[] { wrongProcess })
                    || (bool)canBegin.Invoke(form, null)
                    || !(bool)accept.Invoke(form, new object[] { seen })
                    || (bool)canBegin.Invoke(form, null))
                    return false;
                if ((bool)confirm.Invoke(form, new object[] { false })
                    || (bool)canBegin.Invoke(form, null)
                    || !(bool)confirm.Invoke(form, new object[] { true })
                    || !(bool)canBegin.Invoke(form, null)
                    || (bool)confirm.Invoke(form, new object[] { true }))
                    return false;
            }
            return true;
        }

        private static bool TestFingerprintRecordIsExclusiveAndExact(string temporaryRoot)
        {
            var recordType = typeof(PublicationForm).Assembly.GetType(
                "OrcaPublication.TestFingerprintRecord");
            if (recordType == null) return false;
            var create = recordType.GetMethod("CreateNew", BindingFlags.Static | BindingFlags.NonPublic);
            var read = recordType.GetMethod("Read", BindingFlags.Static | BindingFlags.NonPublic);
            var delete = recordType.GetMethod("Delete", BindingFlags.Static | BindingFlags.NonPublic);
            if (create == null || read == null || delete == null) return false;

            var root = Path.Combine(
                temporaryRoot, "orca-publication-record-test." + Guid.NewGuid().ToString("N"));
            Directory.CreateDirectory(root);
            const string sessionName = "orca-publication-test.A1b2C3";
            const string fingerprint = "0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef";
            const string differentFingerprint = "abcdef0123456789abcdef0123456789abcdef0123456789abcdef0123456789";
            var stage = "create";
            try
            {
                create.Invoke(null, new object[] { root, sessionName, fingerprint });
                stage = "read";
                if ((string)read.Invoke(null, new object[] { root, sessionName }) != fingerprint) return false;
                stage = "duplicate create";
                try
                {
                    create.Invoke(null, new object[] { root, sessionName, differentFingerprint });
                    return false;
                }
                catch (TargetInvocationException error)
                {
                    if (!(error.InnerException is IOException)) return false;
                }
                if ((string)read.Invoke(null, new object[] { root, sessionName }) != fingerprint) return false;
                stage = "mismatched fingerprint";
                try
                {
                    delete.Invoke(null, new object[] { root, sessionName, differentFingerprint });
                    return false;
                }
                catch (TargetInvocationException error)
                {
                    if (!(error.InnerException is InvalidOperationException)) return false;
                }
                stage = "different session";
                try
                {
                    delete.Invoke(null, new object[]
                    {
                        root, "orca-publication-test.Z9x8W7", fingerprint,
                    });
                    return false;
                }
                catch (TargetInvocationException error)
                {
                    if (!(error.InnerException is FileNotFoundException)) return false;
                }
                if ((string)read.Invoke(null, new object[] { root, sessionName }) != fingerprint)
                    return false;
                stage = "delete";
                delete.Invoke(null, new object[] { root, sessionName, fingerprint });
                return !File.Exists(Path.Combine(
                    root, "OrcaPublicationTest714717724." + sessionName + ".sha256"));
            }
            catch (TargetInvocationException error)
            {
                Console.Error.WriteLine(
                    "WINDOWS_TEST_RECORD_STAGE: " + stage + " / "
                    + (error.InnerException == null ? "unknown" : error.InnerException.GetType().Name));
                throw;
            }
            finally
            {
                if (Directory.Exists(root)) Directory.Delete(root, true);
            }
        }

        private static bool CandidateLoadFailureClearsDisplay(
            string candidateId, string canonical, string fingerprint,
            JavaScriptSerializer serializer)
        {
            var response = serializer.Deserialize<Dictionary<string, object>>(
                serializer.Serialize(new Dictionary<string, object>
                {
                    { "canonical_candidate", canonical },
                    { "fingerprint", fingerprint },
                    { "remaining_operations", new object[0] },
                }));
            using (var form = new PublicationForm(
                "http://example.invalid:41234", candidateId, "unused"))
            {
                const BindingFlags instanceMethod = BindingFlags.Instance | BindingFlags.NonPublic;
                var display = typeof(PublicationForm).GetMethod("DisplayCandidate", instanceMethod);
                var refresh = typeof(PublicationForm).GetMethod("RefreshButtons", instanceMethod);
                var candidateBox = (TextBox)typeof(PublicationForm)
                    .GetField("candidateBox", instanceMethod).GetValue(form);
                var registerButton = (Button)typeof(PublicationForm)
                    .GetField("registerButton", instanceMethod).GetValue(form);
                var stateLabel = (Label)typeof(PublicationForm)
                    .GetField("stateLabel", instanceMethod).GetValue(form);
                var fingerprintField = typeof(PublicationForm)
                    .GetField("fingerprint", instanceMethod);
                if (display == null || refresh == null || fingerprintField == null) return false;
                display.Invoke(form, new object[] { response });
                refresh.Invoke(form, null);
                if (String.IsNullOrWhiteSpace(candidateBox.Text) || !registerButton.Enabled)
                    return false;

                var currentSynchronizationContext = SynchronizationContext.Current;
                bool loaded;
                SynchronizationContext.SetSynchronizationContext(null);
                try
                {
                    loaded = form.SwitchCandidateAsync(candidateId).GetAwaiter().GetResult();
                }
                finally
                {
                    SynchronizationContext.SetSynchronizationContext(currentSynchronizationContext);
                }
                return !loaded
                    && String.IsNullOrEmpty(candidateBox.Text)
                    && fingerprintField.GetValue(form) == null
                    && !registerButton.Enabled
                    && stateLabel.Text == "候補の取得に失敗しました。WSL2 の確認サービスと Windows key を確認してください。"
                    && stateLabel.Text.IndexOf(candidateId, StringComparison.Ordinal) < 0;
            }
        }

        public static int Main(string[] arguments)
        {
            if (arguments == null || arguments.Length != 1 || !Path.IsPathRooted(arguments[0]))
                return 8;
            const string candidateId = "demo-0096";
            const string canonical = "{\"id\":\"demo-0096\",\"destination\":\"ローカルのダミー受信先（GitHub への送信なし）\",\"history\":[{\"commit\":\"deadbeef\",\"title\":\"合成履歴\"}],\"pull_request\":{\"title\":\"合成タイトル\",\"body\":\"合成本文\"}}";
            string operationsType = "missing";
            try
            {
                string fingerprint;
                using (var digest = SHA256.Create())
                    fingerprint = Hex(digest.ComputeHash(Encoding.UTF8.GetBytes(canonical)));

                var serializer = new JavaScriptSerializer();
                var responseJson = serializer.Serialize(new Dictionary<string, object>
                {
                    { "canonical_candidate", canonical },
                    { "fingerprint", fingerprint },
                    { "remaining_operations", new object[0] },
                });
                var response = serializer.Deserialize<Dictionary<string, object>>(responseJson);
                operationsType = response["remaining_operations"].GetType().FullName;

                using (var form = new PublicationForm("http://localhost:1", candidateId, "unused"))
                {
                    var display = typeof(PublicationForm).GetMethod(
                        "DisplayCandidate", BindingFlags.Instance | BindingFlags.NonPublic);
                    if (display == null) return 2;
                    display.Invoke(form, new object[] { response });

                    var candidateBox = (TextBox)typeof(PublicationForm)
                        .GetField("candidateBox", BindingFlags.Instance | BindingFlags.NonPublic)
                        .GetValue(form);
                    var approveButton = (Button)typeof(PublicationForm)
                        .GetField("approveButton", BindingFlags.Instance | BindingFlags.NonPublic)
                        .GetValue(form);
                    if (String.IsNullOrWhiteSpace(candidateBox.Text)
                        || !candidateBox.Text.Contains(candidateId)
                        || !candidateBox.Text.Contains("ローカルのダミー受信先")
                        || !candidateBox.Text.Contains("deadbeef")
                        || !candidateBox.Text.Contains("合成履歴")
                        || !candidateBox.Text.Contains("合成本文")
                        || approveButton.Text != "候補を確認して本人確認"
                        || !HasFixedDemoNoSendLabel(form))
                        return 3;
                }

                if (!CandidateLoadFailureClearsDisplay(
                    candidateId, canonical, fingerprint, serializer))
                {
                    Console.Error.WriteLine("WINDOWS_CANDIDATE_LOAD_FAILURE_STATE_REJECTED");
                    return 5;
                }

                if (!ApiRequestsKeepTheTrustedOrigin())
                {
                    Console.Error.WriteLine("WINDOWS_API_REQUEST_BOUNDARY_REJECTED");
                    return 4;
                }

                if (!PreflightRequiresBrowserAccessBeforeRegistration())
                {
                    Console.Error.WriteLine("WINDOWS_PREFLIGHT_GATE_REJECTED");
                    return 6;
                }

                if (!TestFingerprintRecordIsExclusiveAndExact(arguments[0]))
                {
                    Console.Error.WriteLine("WINDOWS_TEST_RECORD_CREATE_NEW_REJECTED");
                    return 7;
                }

                Console.WriteLine("WINDOWS_API_REQUEST_BOUNDARY_OK");
                Console.WriteLine("WINDOWS_CANDIDATE_DISPLAY_OK");
                Console.WriteLine("WINDOWS_CANDIDATE_LOAD_FAILURE_STATE_OK");
                Console.WriteLine("WINDOWS_PREFLIGHT_GATE_OK");
                Console.WriteLine("WINDOWS_TEST_RECORD_CREATE_NEW_OK");
                return 0;
            }
            catch (TargetInvocationException error)
            {
                Console.Error.WriteLine(
                    "WINDOWS_CANDIDATE_DISPLAY_REJECTED: " + operationsType + " / "
                    + (error.InnerException == null ? "unknown" : error.InnerException.GetType().Name));
                return 1;
            }
            catch (Exception error)
            {
                Console.Error.WriteLine("WINDOWS_CANDIDATE_DISPLAY_REJECTED: " + error.GetType().Name);
                return 1;
            }
        }
    }
}
