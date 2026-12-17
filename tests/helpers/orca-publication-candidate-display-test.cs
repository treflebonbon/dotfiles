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

        private static bool RegistrationFailureDetailsAreSafe()
        {
            const BindingFlags staticMethod = BindingFlags.Static | BindingFlags.NonPublic;
            var stageType = typeof(PublicationForm).Assembly.GetType(
                "OrcaPublication.RegistrationFailureStage");
            var cleanupType = typeof(PublicationForm).Assembly.GetType(
                "OrcaPublication.TrialKeyCleanupOutcome");
            var format = typeof(PublicationForm).GetMethod(
                "FormatRegistrationFailure", staticMethod);
            var displayState = typeof(PublicationForm).GetMethod("DisplayState", staticMethod);
            if (stageType == null || cleanupType == null || format == null || displayState == null)
                return false;

            var cleanupUnknown = Enum.Parse(cleanupType, "Unknown");
            var error = new CryptographicException("synthetic-private-detail");
            var cases = new Dictionary<string, string>
            {
                { "KeyCreation", "鍵作成" },
                { "KeyValidation", "属性チェック" },
                { "FingerprintSave", "指紋保存" },
                { "RegistrationRequest", "要求送信" },
                { "SignatureCreation", "署名" },
                { "ProofSubmission", "証明送信" },
                { "BrowserLaunch", "ブラウザー起動" },
                { "RegistrationWait", "登録状態照会" },
            };
            foreach (var item in cases)
            {
                var stage = Enum.Parse(stageType, item.Key);
                var message = (string)format.Invoke(null, new[] { stage, error, cleanupUnknown });
                if (!message.Contains(item.Value)
                    || !message.Contains("CNG 暗号処理エラー")
                    || !message.Contains("状態は未確認")
                    || message.Contains("保持しています")
                    || message.Contains("synthetic-private-detail"))
                    return false;
            }
            var timeoutMessage = (string)format.Invoke(null, new object[]
            {
                Enum.Parse(stageType, "RegistrationRequest"),
                new System.Net.WebException(
                    "synthetic-private-detail", System.Net.WebExceptionStatus.Timeout),
                cleanupUnknown,
            });
            var protocolMessage = (string)format.Invoke(null, new object[]
            {
                Enum.Parse(stageType, "ProofSubmission"),
                new System.Net.WebException(
                    "synthetic-private-detail", null,
                    System.Net.WebExceptionStatus.ProtocolError, null),
                cleanupUnknown,
            });
            var removedMessage = (string)format.Invoke(null, new object[]
            {
                Enum.Parse(stageType, "KeyValidation"), error,
                Enum.Parse(cleanupType, "KeyRemoved"),
            });
            var confirmedRemovedMessage = (string)format.Invoke(null, new object[]
            {
                Enum.Parse(stageType, "FingerprintSave"), error,
                Enum.Parse(cleanupType, "Removed"),
            });
            var knownCryptoMessage = (string)format.Invoke(null, new object[]
            {
                Enum.Parse(stageType, "KeyCreation"),
                new CryptographicException(unchecked((int)0x80090016)), cleanupUnknown,
            });
            var unknownCryptoMessage = (string)format.Invoke(null, new object[]
            {
                Enum.Parse(stageType, "KeyCreation"),
                new CryptographicException(unchecked((int)0x81234567)), cleanupUnknown,
            });
            return timeoutMessage.Contains("通信タイムアウト")
                && protocolMessage.Contains("HTTP 応答拒否")
                && removedMessage.Contains("試験鍵の削除を確認")
                && removedMessage.Contains("指紋記録の状態は未確認")
                && confirmedRemovedMessage.Contains("試験鍵と指紋記録の削除を確認")
                && knownCryptoMessage.Contains("0x80090016")
                && !unknownCryptoMessage.Contains("0x81234567")
                && !timeoutMessage.Contains("synthetic-private-detail")
                && !protocolMessage.Contains("synthetic-private-detail")
                && !knownCryptoMessage.Contains("NTE_BAD_KEYSET")
                && PublicationForm.ExpiredState == "expired"
                && (string)displayState.Invoke(
                    null, new object[] { PublicationForm.ExpiredState }) == "期限切れ"
                && (string)displayState.Invoke(
                    null, new object[] { "期限切れ" }) == "確認中";
        }

        private static TrialKeyValidationException ValidateTrialKeyAttributeDescriptor(object[] attributes)
        {
            try
            {
                PublicationForm.ValidateTrialKeyAttributes(
                    (string)attributes[0],
                    (string)attributes[1],
                    (string)attributes[2],
                    (byte[])attributes[3],
                    (string)attributes[4],
                    (CngKeyUsages)attributes[5],
                    (CngExportPolicies)attributes[6],
                    (bool)attributes[7],
                    (bool)attributes[8]);
                return null;
            }
            catch (TrialKeyValidationException error)
            {
                return error;
            }
        }

        private static byte[] SyntheticPublicBlob(string magic, uint coordinateLength, int coordinateBytes)
        {
            var blob = new byte[8 + coordinateBytes];
            var magicBytes = Encoding.ASCII.GetBytes(magic);
            if (magicBytes.Length == 4) Buffer.BlockCopy(magicBytes, 0, blob, 0, 4);
            blob[4] = (byte)(coordinateLength & 0xff);
            blob[5] = (byte)((coordinateLength >> 8) & 0xff);
            blob[6] = (byte)((coordinateLength >> 16) & 0xff);
            blob[7] = (byte)((coordinateLength >> 24) & 0xff);
            for (var index = 8; index < blob.Length; index++)
                blob[index] = (byte)(index - 8);
            return blob;
        }

        private static bool TrialPublicBlobFormatIsStrict()
        {
            var valid = SyntheticPublicBlob("ECS1", 32, 64);
            if (!PublicationForm.IsTrialP256EcdsaPublicBlob(valid)) return false;
            var invalid = new[]
            {
                (byte[])null,
                new byte[7],
                SyntheticPublicBlob("FAKE", 32, 64),
                SyntheticPublicBlob("ECK1", 32, 64),
                SyntheticPublicBlob("ECK2", 32, 96),
                SyntheticPublicBlob("ECS2", 32, 96),
                SyntheticPublicBlob("ECS3", 48, 96),
                SyntheticPublicBlob("ECS1", 48, 64),
                SyntheticPublicBlob("ECS1", 32, 63),
                SyntheticPublicBlob("ECS1", 32, 65),
            };
            foreach (var blob in invalid)
                if (PublicationForm.IsTrialP256EcdsaPublicBlob(blob)) return false;

            var validAttributes = new object[]
            {
                "OrcaPublicationTest714717724",
                "Microsoft Platform Crypto Provider",
                "ECDSA",
                valid,
                "nistP256",
                CngKeyUsages.Signing,
                CngExportPolicies.None,
                false,
                false,
            };
            var ecdhBlob = SyntheticPublicBlob("ECK1", 32, 64);
            var invalidAttributes = (object[])validAttributes.Clone();
            invalidAttributes[3] = ecdhBlob;
            var error = ValidateTrialKeyAttributeDescriptor(invalidAttributes);
            if (error == null || error.Failures != TrialKeyAttributeFailures.PublicBlob)
                return false;
            var message = PublicationForm.FormatRegistrationFailure(
                RegistrationFailureStage.KeyValidation,
                error, TrialKeyCleanupOutcome.Unknown);
            return message.Contains("公開鍵形式・サイズ")
                && !message.Contains("ECK1")
                && !message.Contains(Convert.ToBase64String(ecdhBlob))
                && !message.Contains(error.Message);
        }

        private static bool TrialKeyAttributeFailuresAreSafe()
        {
            object[] valid =
            {
                "OrcaPublicationTest714717724",
                "Microsoft Platform Crypto Provider",
                "ECDSA",
                SyntheticPublicBlob("ECS1", 32, 64),
                "nistP256",
                CngKeyUsages.Signing,
                CngExportPolicies.None,
                false,
                false,
            };
            if (ValidateTrialKeyAttributeDescriptor(valid) != null)
                return false;

            var cases = new[]
            {
                new { Failure = TrialKeyAttributeFailures.KeyName, Index = 0, Value = (object)"private-key-name-marker", Label = "鍵名", Sensitive = "private-key-name-marker" },
                new { Failure = TrialKeyAttributeFailures.Provider, Index = 1, Value = (object)"private-provider-marker", Label = "プロバイダー", Sensitive = "private-provider-marker" },
                new { Failure = TrialKeyAttributeFailures.AlgorithmGroup, Index = 2, Value = (object)"private-algorithm-marker", Label = "アルゴリズム群", Sensitive = "private-algorithm-marker" },
                new { Failure = TrialKeyAttributeFailures.PublicBlob, Index = 3, Value = (object)SyntheticPublicBlob("ECS2", 32, 96), Label = "公開鍵形式・サイズ", Sensitive = "ECS2" },
                new { Failure = TrialKeyAttributeFailures.CurveName, Index = 4, Value = (object)"private-curve-marker", Label = "曲線", Sensitive = "private-curve-marker" },
                new { Failure = TrialKeyAttributeFailures.KeyUsage, Index = 5, Value = (object)(CngKeyUsages)0, Label = "用途", Sensitive = "0" },
                new { Failure = TrialKeyAttributeFailures.ExportPolicy, Index = 6, Value = (object)CngExportPolicies.AllowExport, Label = "秘密鍵エクスポート設定", Sensitive = CngExportPolicies.AllowExport.ToString() },
                new { Failure = TrialKeyAttributeFailures.Ephemeral, Index = 7, Value = (object)true, Label = "永続性", Sensitive = "True" },
                new { Failure = TrialKeyAttributeFailures.MachineKey, Index = 8, Value = (object)true, Label = "利用者スコープ", Sensitive = "True" },
            };
            foreach (var item in cases)
            {
                var input = (object[])valid.Clone();
                input[item.Index] = item.Value;
                var error = ValidateTrialKeyAttributeDescriptor(input);
                if (error == null || error.Failures != item.Failure) return false;
                var message = PublicationForm.FormatRegistrationFailure(
                    RegistrationFailureStage.KeyValidation,
                    error, TrialKeyCleanupOutcome.Unknown);
                if (!message.Contains("検査拒否（" + item.Label + "）")
                    || message.Contains(item.Sensitive)
                    || message.Contains(error.Message))
                    return false;
            }

            var trailingNul = (object[])valid.Clone();
            trailingNul[4] = "nistP256\0";
            if (ValidateTrialKeyAttributeDescriptor(trailingNul) != null)
                return false;
            var alternateCurve = (object[])valid.Clone();
            alternateCurve[4] = "secP256r1";
            if (ValidateTrialKeyAttributeDescriptor(alternateCurve) != null)
                return false;
            var leadingNul = (object[])valid.Clone();
            leadingNul[4] = "\0nistP256";
            var leadingError = ValidateTrialKeyAttributeDescriptor(leadingNul);
            if (leadingError == null || leadingError.Failures != TrialKeyAttributeFailures.CurveName)
                return false;

            var multiple = (object[])valid.Clone();
            multiple[0] = "private-key-name-marker";
            multiple[1] = "private-provider-marker";
            multiple[4] = "private-curve-marker";
            multiple[5] = default(CngKeyUsages);
            var multipleError = ValidateTrialKeyAttributeDescriptor(multiple);
            if (multipleError == null || multipleError.Failures != (TrialKeyAttributeFailures.KeyName
                | TrialKeyAttributeFailures.Provider
                | TrialKeyAttributeFailures.CurveName
                | TrialKeyAttributeFailures.KeyUsage)) return false;
            var multipleMessage = PublicationForm.FormatRegistrationFailure(
                RegistrationFailureStage.KeyValidation,
                multipleError, TrialKeyCleanupOutcome.Unknown);
            return multipleMessage.Contains("鍵名")
                && multipleMessage.Contains("プロバイダー")
                && multipleMessage.Contains("曲線")
                && multipleMessage.Contains("用途")
                && !multipleMessage.Contains("private-key-name-marker")
                && !multipleMessage.Contains("private-provider-marker")
                && !multipleMessage.Contains("private-curve-marker")
                && !multipleMessage.Contains(multipleError.Message);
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

                if (!RegistrationFailureDetailsAreSafe())
                {
                    Console.Error.WriteLine("WINDOWS_REGISTRATION_DIAGNOSTICS_REJECTED");
                    return 9;
                }

                if (!TrialPublicBlobFormatIsStrict())
                {
                    Console.Error.WriteLine("WINDOWS_TRIAL_PUBLIC_BLOB_FORMAT_REJECTED");
                    return 11;
                }

                if (!TrialKeyAttributeFailuresAreSafe())
                {
                    Console.Error.WriteLine("WINDOWS_TRIAL_KEY_ATTRIBUTE_DIAGNOSTICS_REJECTED");
                    return 10;
                }

                Console.WriteLine("WINDOWS_API_REQUEST_BOUNDARY_OK");
                Console.WriteLine("WINDOWS_CANDIDATE_DISPLAY_OK");
                Console.WriteLine("WINDOWS_CANDIDATE_LOAD_FAILURE_STATE_OK");
                Console.WriteLine("WINDOWS_PREFLIGHT_GATE_OK");
                Console.WriteLine("WINDOWS_TEST_RECORD_CREATE_NEW_OK");
                Console.WriteLine("WINDOWS_REGISTRATION_DIAGNOSTICS_OK");
                Console.WriteLine("WINDOWS_TRIAL_PUBLIC_BLOB_FORMAT_OK");
                Console.WriteLine("WINDOWS_TRIAL_KEY_ATTRIBUTE_DIAGNOSTICS_OK");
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
