class Jalonne < Formula
  desc "Inspect Git submissions and resume local workspaces"
  homepage "https://github.com/Fallrod2/Jalonne"
  url "https://github.com/Fallrod2/Jalonne/releases/download/v0.4.0/jalonne-0.4.0-source.tar.gz"
  sha256 "ac148a0cef65eb8bcf6cc1c5304120100b749fd6c979850029f42aa533eb7d4e"
  license "MIT"

  depends_on "git"

  def install
    system "make", "install", "PREFIX=#{prefix}"
  end

  test do
    assert_match version.to_s, shell_output("#{bin}/j --version")
    assert_match "JALONNE", shell_output("#{bin}/j --plain")
  end
end
