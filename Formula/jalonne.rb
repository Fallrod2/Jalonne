class Jalonne < Formula
  desc "Inspect Git submissions and resume local workspaces"
  homepage "https://github.com/Fallrod2/Jalonne"
  url "https://github.com/Fallrod2/Jalonne/releases/download/v0.2.0/jarvis-0.2.0-source.tar.gz"
  sha256 "a50889a1b514250c911737dd24cfbf6a236a9570bf7391c3b5b8cbc41fa61297"
  license "MIT"

  depends_on "git"

  def install
    system "make", "install", "PREFIX=#{prefix}"
  end

  test do
    assert_match version.to_s, shell_output("#{bin}/j --version")
    assert_match "JARVIS", shell_output("#{bin}/j --plain")
  end
end
