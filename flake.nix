{
  description = "Selli - Android build shell (JDK 17, Android SDK platform 33, build-tools 35.0.0)";

  inputs.nixpkgs.url = "github:NixOS/nixpkgs/nixos-unstable";

  outputs = { nixpkgs, ... }:
    let
      system = "x86_64-linux";
      pkgs = import nixpkgs {
        inherit system;
        config.allowUnfree = true;
        config.android_sdk.accept_license = true;
      };
      # compileSdk 33 comes from mastodon/build.gradle; 35.0.0 is the default
      # build-tools version of AGP 8.10.1 and also provides zipalign and apksigner.
      buildToolsVersion = "35.0.0";
      android = pkgs.androidenv.composeAndroidPackages {
        platformVersions = [ "33" ];
        buildToolsVersions = [ buildToolsVersion ];
        includeEmulator = false;
        includeSystemImages = false;
        includeNDK = false;
      };
      sdk = "${android.androidsdk}/libexec/android-sdk";
    in
    {
      devShells.${system} = {
        default = pkgs.mkShell {
          packages = [ pkgs.jdk17 android.androidsdk ];
          JAVA_HOME = pkgs.jdk17.home;
          ANDROID_HOME = sdk;
          ANDROID_SDK_ROOT = sdk;
          SELLI_BUILD_TOOLS = "${sdk}/build-tools/${buildToolsVersion}";
          # The aapt2 that AGP downloads from Maven is dynamically linked and does not run on NixOS.
          GRADLE_OPTS = "-Dorg.gradle.project.android.aapt2FromMavenOverride=${sdk}/build-tools/${buildToolsVersion}/aapt2";
        };
        # Tools of scripts/make-launcher-icon.py, which generates the launcher icon resources.
        icon = pkgs.mkShell {
          packages = [
            (pkgs.python3.withPackages (p: [ p.numpy p.pillow p.scipy ]))
            pkgs.potrace
          ];
        };
      };
    };
}
